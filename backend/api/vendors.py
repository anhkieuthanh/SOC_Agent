import os
import uuid
import hashlib
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, distinct, case
from pydantic import BaseModel, ConfigDict

from backend.database.config import get_db
from backend.database.models import VendorDocument, RequirementReference
from backend.storage.minio_client import MinIOStorage
from backend.services.hindsight_client import HindsightClient, get_bank_id_for_vendor
from backend.services.audit_logger import log_audit_event_async

router = APIRouter()

# --- Pydantic Schema Definitions ---

class VendorFolderResponse(BaseModel):
    vendor_name: str
    document_count: int
    latest_upload: Optional[datetime] = None


class VendorDocumentResponse(BaseModel):
    id: uuid.UUID
    vendor_name: str
    document_name: str
    minio_path: str
    hindsight_doc_id: Optional[str] = None
    file_hash: str
    is_archived: bool
    ingestion_status: Optional[str] = None
    progress_step: Optional[str] = None
    ingestion_error: Optional[str] = None
    uploaded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CreateVendorFolderRequest(BaseModel):
    vendor_name: str


# --- Endpoints ---

@router.get("/api/vendors", response_model=List[VendorFolderResponse])
async def list_vendor_folders(db: AsyncSession = Depends(get_db)):
    """Lấy danh sách các thư mục hãng (vendor folders) và số lượng tài liệu."""
    result = await db.execute(
        select(
            VendorDocument.vendor_name,
            func.count(case((VendorDocument.document_name != "__folder_placeholder__", VendorDocument.id))).label("document_count"),
            func.max(VendorDocument.uploaded_at).label("latest_upload")
        )
        .filter(VendorDocument.is_archived == False)
        .group_by(VendorDocument.vendor_name)
        .order_by(VendorDocument.vendor_name.asc())
    )
    rows = result.all()
    return [
        VendorFolderResponse(
            vendor_name=row.vendor_name,
            document_count=row.document_count,
            latest_upload=row.latest_upload
        )
        for row in rows
    ]


@router.post("/api/vendors/folders")
async def create_vendor_folder(payload: CreateVendorFolderRequest, db: AsyncSession = Depends(get_db)):
    """Tạo thư mục hãng mới (explicit). Kiểm tra trùng lặp tên hãng."""
    vendor_name = payload.vendor_name.strip()
    if not vendor_name:
        raise HTTPException(status_code=400, detail="Vendor name cannot be empty")

    # Kiểm tra đã tồn tại chưa (có bất kỳ tài liệu nào với vendor_name này chưa)
    existing = await db.execute(
        select(VendorDocument.vendor_name)
        .filter(VendorDocument.vendor_name == vendor_name, VendorDocument.is_archived == False)
        .limit(1)
    )
    if existing.scalars().first() is not None:
        raise HTTPException(status_code=409, detail=f"Vendor folder '{vendor_name}' already exists")

    # Tạo bank tương ứng trên Hindsight
    try:
        hindsight = HindsightClient()
        bank_id = get_bank_id_for_vendor(vendor_name)
        hindsight.create_bank(bank_id)
    except Exception as e:
        print(f"Warning: Failed to create bank in Hindsight: {e}")

    # Tạo một bản ghi placeholder (sẽ bị xóa khi có doc thật upload)
    placeholder = VendorDocument(
        vendor_name=vendor_name,
        document_name="__folder_placeholder__",
        minio_path="",
        hindsight_doc_id=None,
        file_hash="placeholder",
        is_archived=False,
        ingestion_status="FOLDER_PLACEHOLDER",
    )
    db.add(placeholder)
    await db.commit()

    return {"status": "created", "vendor_name": vendor_name}


@router.get("/api/vendors/{vendor_name}/documents", response_model=List[VendorDocumentResponse])
async def list_vendor_documents(vendor_name: str, db: AsyncSession = Depends(get_db)):
    """Lấy danh sách tài liệu trong thư mục hãng (không bao gồm archived và placeholder)."""
    result = await db.execute(
        select(VendorDocument)
        .filter(
            VendorDocument.vendor_name == vendor_name,
            VendorDocument.is_archived == False,
            VendorDocument.document_name != "__folder_placeholder__"
        )
        .order_by(VendorDocument.uploaded_at.desc())
    )
    return result.scalars().all()


@router.post("/api/vendors/{vendor_name}/documents", response_model=VendorDocumentResponse)
async def upload_vendor_document(
    vendor_name: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db)
):
    """Tải lên tài liệu hãng và kích hoạt Celery ingestion task bất đồng bộ."""
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="File is empty")

    # Xác thực định dạng file
    allowed_extensions = {".pdf", ".docx", ".xlsx", ".xls", ".pptx"}
    _, ext = os.path.splitext(file.filename or "")
    ext = ext.lower()
    if ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Allowed: {', '.join(allowed_extensions)}"
        )

    # Kiểm tra trùng lặp bằng SHA256
    file_hash = hashlib.sha256(file_bytes).hexdigest()
    existing = await db.execute(
        select(VendorDocument).filter(
            VendorDocument.file_hash == file_hash,
            VendorDocument.is_archived == False,
            VendorDocument.document_name != "__folder_placeholder__"
        )
    )
    if existing.scalars().first() is not None:
        raise HTTPException(status_code=409, detail="This document has already been uploaded (duplicate content detected)")

    # Tải file lên MinIO
    try:
        storage = MinIOStorage(
            endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
            access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
            secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
            secure=False
        )

        content_type_map = {
            ".pdf": "application/pdf",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".xls": "application/vnd.ms-excel",
            ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        }
        content_type = content_type_map.get(ext, "application/octet-stream")
        
        import re
        vendor_dir = re.sub(r'[^a-zA-Z0-9_-]+', '-', vendor_name.lower()).strip('-') or "unnamed"
        doc_id = uuid.uuid4()
        filename_val = file.filename or f"document{ext}"
        object_key = f"vendors/{vendor_dir}/{str(doc_id)}/{filename_val}"
        storage.upload_file("vendor-docs", object_key, file_bytes, content_type)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to upload to storage: {str(e)}")

    # Tạo bản ghi database với trạng thái PENDING
    doc = VendorDocument(
        id=doc_id,
        vendor_name=vendor_name,
        document_name=filename_val,
        minio_path=f"vendor-docs/{object_key}",
        hindsight_doc_id=None,
        file_hash=file_hash,
        is_archived=False,
        ingestion_status="PENDING",
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    # Kích hoạt Celery task nạp tài liệu bất đồng bộ
    try:
        from backend.worker.tasks import ingest_vendor_document_task
        ingest_vendor_document_task.delay(str(doc.id), vendor_name, file.filename or f"document{ext}", f"vendor-docs/{object_key}")
    except Exception as e:
        print(f"Warning: Celery vendor ingestion task could not be queued: {str(e)}")

    return doc


@router.get("/api/vendors/documents/{document_id}/status")
async def get_document_ingestion_status(document_id: str, db: AsyncSession = Depends(get_db)):
    """Kiểm tra trạng thái nạp tài liệu (ingestion status) cho polling từ frontend."""
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid document UUID format")

    result = await db.execute(select(VendorDocument).filter(VendorDocument.id == doc_uuid))
    doc = result.scalars().first()
    if not doc:
        raise HTTPException(status_code=404, detail="Vendor document not found")

    return {
        "id": str(doc.id),
        "ingestion_status": doc.ingestion_status,
        "ingestion_error": doc.ingestion_error,
        "hindsight_doc_id": doc.hindsight_doc_id
    }


@router.post("/api/vendors/documents/{document_id}/retry", response_model=VendorDocumentResponse)
async def retry_vendor_document_ingestion(document_id: str, db: AsyncSession = Depends(get_db)):
    """Thử lại quá trình nạp tài liệu hãng bị lỗi."""
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid document UUID format")

    result = await db.execute(select(VendorDocument).filter(VendorDocument.id == doc_uuid))
    doc = result.scalars().first()
    if not doc:
        raise HTTPException(status_code=404, detail="Vendor document not found")

    # Chỉ cho phép retry khi trạng thái là FAILED
    if doc.ingestion_status != "FAILED":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot retry document ingestion with status '{doc.ingestion_status}'"
        )

    # Cập nhật trạng thái về PENDING và xóa thông báo lỗi cũ
    doc.ingestion_status = "PENDING"
    doc.ingestion_error = None
    await db.commit()
    await db.refresh(doc)

    # Kích hoạt lại Celery task nạp tài liệu bất đồng bộ
    try:
        from backend.worker.tasks import ingest_vendor_document_task
        ingest_vendor_document_task.delay(
            str(doc.id),
            doc.vendor_name,
            doc.document_name,
            doc.minio_path
        )
    except Exception as e:
        print(f"Warning: Celery vendor ingestion task could not be queued during retry: {str(e)}")

    return doc


@router.delete("/api/vendors/documents/{document_id}")
async def delete_vendor_document(document_id: str, db: AsyncSession = Depends(get_db)):
    """Xóa tài liệu hãng (soft-delete nếu đang dùng trong dự án, hard-delete nếu chưa dùng)."""
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid document UUID format")

    result = await db.execute(select(VendorDocument).filter(VendorDocument.id == doc_uuid))
    doc = result.scalars().first()
    if not doc:
        raise HTTPException(status_code=404, detail="Vendor document not found")

    # Kiểm tra xem tài liệu có đang được bất kỳ dự án nào sử dụng không
    ref_check = await db.execute(
        select(RequirementReference).filter(RequirementReference.vendor_document_id == doc_uuid)
    )
    in_use = ref_check.scalars().first() is not None

    if in_use:
        # XÓA MỀM (Soft-delete): Chỉ đánh dấu lưu trữ và xóa khỏi Hindsight
        doc.is_archived = True
        if doc.hindsight_doc_id:
            try:
                hindsight = HindsightClient()
                bank_id = get_bank_id_for_vendor(doc.vendor_name)
                hindsight.delete_document(doc.hindsight_doc_id, bank_id)
            except Exception as e:
                print(f"Warning: Failed to delete soft-deleted document {doc.hindsight_doc_id} from Hindsight: {e}")

        await log_audit_event_async(
            db,
            event_type="DOC_SOFT_DELETE",
            severity="INFO",
            message=f"Soft-deleted in-use vendor document {doc.document_name}",
            details={"document_id": str(doc.id), "hindsight_doc_id": doc.hindsight_doc_id}
        )
        await db.commit()
        return {
            "status": "soft_deleted",
            "message": "Document is currently in use. Soft-deleted instead of hard deletion. Deleted from index."
        }
    else:
        # XÓA CỨNG (Hard-delete): Xóa hoàn toàn khỏi Postgres, MinIO và Hindsight
        try:
            storage = MinIOStorage(
                endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
                access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
                secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
                secure=False
            )
            hindsight = HindsightClient()
            
            if doc.hindsight_doc_id:
                try:
                    bank_id = get_bank_id_for_vendor(doc.vendor_name)
                    hindsight.delete_document(doc.hindsight_doc_id, bank_id)
                except Exception:
                    pass  # Best-effort cleanup
            
            # 2. Xóa trên MinIO
            if doc.minio_path and "/" in doc.minio_path:
                bucket, key = doc.minio_path.split("/", 1)
                try:
                    storage.delete_file(bucket, key)
                except Exception:
                    pass  # Best-effort cleanup
            
            # 3. Xóa trong Postgres database
            await db.delete(doc)
            
            await log_audit_event_async(
                db,
                event_type="DOC_HARD_DELETE",
                severity="INFO",
                message=f"Hard-deleted unused vendor document {doc.document_name}",
                details={"document_id": str(doc_uuid)}
            )
            await db.commit()
            return {
                "status": "hard_deleted",
                "message": "Document deleted completely from database, storage, and index."
            }
        except Exception as e:
            await db.rollback()
            raise HTTPException(status_code=500, detail=f"Failed to delete document: {str(e)}")


@router.delete("/api/vendors/folders/{vendor_name}")
async def delete_vendor_folder(vendor_name: str, db: AsyncSession = Depends(get_db)):
    """Xóa thư mục hãng (chỉ placeholder, nếu không còn document nào)."""
    result = await db.execute(
        select(VendorDocument).filter(
            VendorDocument.vendor_name == vendor_name,
            VendorDocument.is_archived == False,
            VendorDocument.document_name != "__folder_placeholder__"
        )
    )
    real_docs = result.scalars().all()
    if len(real_docs) > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot delete vendor folder '{vendor_name}': it still contains {len(real_docs)} document(s). Delete all documents first."
        )

    # Xóa placeholder(s)
    placeholder_result = await db.execute(
        select(VendorDocument).filter(
            VendorDocument.vendor_name == vendor_name,
            VendorDocument.document_name == "__folder_placeholder__"
        )
    )
    for ph in placeholder_result.scalars().all():
        await db.delete(ph)
    await db.commit()
    return {"status": "deleted", "vendor_name": vendor_name}
