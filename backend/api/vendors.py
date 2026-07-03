import os
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.database.config import get_db
from backend.database.models import VendorDocument, RequirementReference
from backend.storage.minio_client import MinIOStorage
from backend.services.hindsight_client import HindsightClient
from backend.services.audit_logger import log_audit_event_async

router = APIRouter()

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
        # XÓA MỀM (Soft-delete): Chỉ đánh dấu lưu trữ
        doc.is_archived = True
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
            "message": "Document is currently in use. Soft-deleted instead of hard deletion."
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
            
            # 1. Xóa trên Hindsight
            hindsight.delete_document(doc.hindsight_doc_id)
            
            # 2. Xóa trên MinIO
            if doc.minio_path and "/" in doc.minio_path:
                bucket, key = doc.minio_path.split("/", 1)
                storage.delete_file(bucket, key)
            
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
