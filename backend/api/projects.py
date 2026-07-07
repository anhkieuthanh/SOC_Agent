import os
import io
import re
import uuid
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete, func
from pydantic import BaseModel, ConfigDict

from sqlalchemy.orm import joinedload
from backend.database.config import get_db, SyncSessionLocal
from backend.database.models import Project, ProjectRequirement, RequirementHistory, Customer, DictionaryTerm, RequirementReference
from backend.storage.minio_client import MinIOStorage
from backend.services.validation import validate_rfp_file, ValidationError
from backend.services.overwriter import InPlaceOverwriter

router = APIRouter()

# --- Pydantic Schema Definitions ---
class ProjectResponse(BaseModel):
    id: uuid.UUID
    name: str
    customer_id: uuid.UUID
    customer_name: str
    status: str
    created_at: datetime
    elapsed_time_seconds: Optional[int] = None
    api_cost: float
    api_cost_llm: float
    api_cost_embedding: float
    api_cost_rerank: float
    rfp_file_minio_path: Optional[str] = None
    rfp_original_filename: Optional[str] = None
    result_file_minio_path: Optional[str] = None
    zip_file_minio_path: Optional[str] = None
    total_rows: int
    processed_rows: int
    target_vendor: Optional[str] = None
    target_models: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class RequirementResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    requirement_text: str
    compliance_status: Optional[str] = None
    approval_status: str
    response_text: Optional[str] = None
    requirement_spec: Optional[str] = None
    bid_spec: Optional[str] = None
    reference_text: Optional[str] = None
    processing_log: Optional[str] = None
    current_version: int
    row_index: int
    sheet_name: Optional[str] = None
    table_index: Optional[int] = None
    translated_query: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

# Response models for history
class RequirementHistoryResponse(BaseModel):
    id: uuid.UUID
    requirement_id: uuid.UUID
    version_number: int
    compliance_status: str
    approval_status: str
    response_text: str
    requirement_spec: Optional[str] = None
    bid_spec: Optional[str] = None
    reference_text: Optional[str] = None
    processing_log: Optional[str] = None
    updated_at: datetime
    updated_by: str

    model_config = ConfigDict(from_attributes=True)

class ChatRequest(BaseModel):
    message: str

class ChatResponse(BaseModel):
    success: bool
    message: str

class RequirementUpdateRequest(BaseModel):
    compliance_status: str
    response_text: Optional[str] = None
    requirement_spec: Optional[str] = None
    bid_spec: Optional[str] = None
    reference_text: Optional[str] = None

class ContributeKnowledgeRequest(BaseModel):
    comment_text: str
    target_bank: str


class GlossaryTermResponse(BaseModel):
    id: uuid.UUID
    project_id: Optional[uuid.UUID] = None
    vietnamese_term: str
    english_translation: str
    is_approved: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SaveGlossaryTermRequest(BaseModel):
    vietnamese_term: str
    english_translation: str


class ApproveGlossaryTermsRequest(BaseModel):
    term_ids: List[uuid.UUID]

# --- API Endpoints ---

@router.get("/api/projects", response_model=List[ProjectResponse])
async def get_projects(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Project)
        .options(joinedload(Project.customer))
        .order_by(Project.created_at.desc())
    )
    projects = result.scalars().all()
    return projects

@router.get("/api/projects/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: str, db: AsyncSession = Depends(get_db)):
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")
    result = await db.execute(
        select(Project)
        .options(joinedload(Project.customer))
        .filter(Project.id == proj_uuid)
    )
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.get("/api/projects/{project_id}/progress")
async def get_project_progress(project_id: str, db: AsyncSession = Depends(get_db)):
    """Lấy thông tin tiến độ của dự án (trạng thái, dòng đã xử lý, tổng số dòng)."""
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")

    result = await db.execute(select(Project).filter(Project.id == proj_uuid))
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    return {
        "status": project.status,
        "processed_rows": project.processed_rows,
        "total_rows": project.total_rows
    }

@router.post("/api/projects/preview")
async def preview_project_file(
    file: UploadFile = File(...),
    old_temp_file_path: Optional[str] = Query(None)
):
    """Đọc nhanh cấu trúc tệp RFP, trả về xem trước 5 dòng đầu và gợi ý nhận diện cột cho mỗi Sheet/Bảng."""
    from openpyxl import load_workbook
    from docx import Document
    from backend.worker.tasks import detect_columns

    file_bytes = await file.read()

    # 1. Xác thực tệp tin đầu vào
    try:
        validate_rfp_file(file.filename, file_bytes)
    except ValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # 2. Khởi tạo MinIO storage
    try:
        storage = MinIOStorage(
            endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
            access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
            secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
            secure=False
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to initialize storage: {str(e)}")

    # 3. Nếu có tệp tạm cũ (người dùng đổi file), xóa dọn dẹp
    if old_temp_file_path and "/" in old_temp_file_path:
        try:
            old_bucket, old_key = old_temp_file_path.split("/", 1)
            storage.delete_file(old_bucket, old_key)
        except Exception:
            pass  # Bỏ qua lỗi xóa tệp cũ

    # 4. Lưu tệp tạm lên MinIO
    _, ext = os.path.splitext(file.filename)
    temp_object_key = f"temp/{str(uuid.uuid4())}{ext}"
    storage.upload_file("rfp-requests", temp_object_key, file_bytes, file.content_type or "application/octet-stream")
    temp_file_path = f"rfp-requests/{temp_object_key}"

    # 5. Trích xuất preview và candidate mappings
    items = []
    ext_lower = ext.lower()
    max_preview_rows = 5

    if ext_lower in (".xlsx", ".xls"):
        wb = load_workbook(io.BytesIO(file_bytes), read_only=True)
        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            if sheet.max_row is None or sheet.max_row < 1:
                continue

            # Đọc headers
            headers = []
            for col in range(1, (sheet.max_column or 0) + 1):
                val = sheet.cell(row=1, column=col).value
                headers.append(str(val).strip() if val is not None else "")

            # Đọc tối đa 5 dòng preview (bắt đầu từ dòng 2)
            preview_rows = []
            for r_idx in range(2, min((sheet.max_row or 1) + 1, 2 + max_preview_rows)):
                row_data = []
                for col in range(1, (sheet.max_column or 0) + 1):
                    val = sheet.cell(row=r_idx, column=col).value
                    row_data.append(str(val).strip() if val is not None else "")
                preview_rows.append(row_data)

            # Dự đoán cột ứng viên
            req_col, status_col, resp_col = detect_columns(headers)

            items.append({
                "id": f"sheet_{sheet_name}",
                "type": "excel",
                "name": sheet_name,
                "headers": headers,
                "preview_rows": preview_rows,
                "candidate_mapping": {
                    "req_col": req_col,
                    "status_col": status_col,
                    "resp_col": resp_col
                },
                "skip": False
            })
        wb.close()

    elif ext_lower == ".docx":
        doc = Document(io.BytesIO(file_bytes))
        for t_idx, table in enumerate(doc.tables):
            if not table.rows:
                continue

            # Đọc headers từ hàng đầu tiên
            headers = [cell.text.strip() for cell in table.rows[0].cells]

            # Đọc tối đa 5 dòng preview (bắt đầu từ dòng 1 = hàng dữ liệu đầu tiên)
            preview_rows = []
            for r_idx in range(1, min(len(table.rows), 1 + max_preview_rows)):
                row_data = [cell.text.strip() for cell in table.rows[r_idx].cells]
                preview_rows.append(row_data)

            # Dự đoán cột ứng viên
            req_col, status_col, resp_col = detect_columns(headers)

            items.append({
                "id": f"table_{t_idx}",
                "type": "table",
                "name": f"Bảng {t_idx + 1}",
                "headers": headers,
                "preview_rows": preview_rows,
                "candidate_mapping": {
                    "req_col": req_col,
                    "status_col": status_col,
                    "resp_col": resp_col
                },
                "skip": False
            })

    return {
        "temp_file_path": temp_file_path,
        "original_filename": file.filename,
        "items": items
    }

@router.post("/api/projects", response_model=ProjectResponse)
async def create_project(
    name: str = Form(...),
    customer_id: str = Form(...),
    target_vendor: str = Form(...),
    target_models: Optional[str] = Form(None),
    temp_file_path: str = Form(...),
    rfp_original_filename: str = Form(""),
    column_mapping: str = Form("{}"),
    db: AsyncSession = Depends(get_db)
):
    """Tạo dự án từ tệp tạm đã preview, lưu column_mapping và kích hoạt Celery Task."""
    import json as json_module

    # 1. Parse column_mapping JSON
    try:
        column_mapping_dict = json_module.loads(column_mapping)
    except json_module.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid column_mapping JSON")

    # Validate column_mapping structure
    for key, config in column_mapping_dict.items():
        if not isinstance(config, dict):
            raise HTTPException(status_code=400, detail=f"Invalid mapping config for {key}")
        if not config.get("skip", False):
            vendor = config.get("vendor", "")
            models = config.get("models", "")
            if not vendor or not str(vendor).strip():
                raise HTTPException(status_code=400, detail=f"Vendor is required for category '{key}'")
            if not models or not str(models).strip():
                raise HTTPException(status_code=400, detail=f"Models are required for category '{key}'")


    # 2. Khởi tạo MinIO storage client
    try:
        storage = MinIOStorage(
            endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
            access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
            secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
            secure=False
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to initialize storage: {str(e)}")

    # 3. Tải tệp từ đường dẫn tạm trên MinIO
    if not temp_file_path or "/" not in temp_file_path:
        raise HTTPException(status_code=400, detail="Invalid temp_file_path")

    temp_bucket, temp_key = temp_file_path.split("/", 1)
    try:
        file_bytes = storage.download_file(temp_bucket, temp_key)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to download temp file: {str(e)}")

    # 4. Tạo mới dự án lưu vào database
    try:
        cust_uuid = uuid.UUID(customer_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid customer UUID format")

    cust_result = await db.execute(select(Customer).filter(Customer.id == cust_uuid))
    customer = cust_result.scalars().first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    project = Project(
        name=name,
        customer_id=customer.id,
        target_vendor=target_vendor,
        target_models=target_models,
        column_mapping=column_mapping_dict,
        rfp_original_filename=rfp_original_filename or None,
        status="PROCESSING",
        total_rows=0,
        processed_rows=0
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)

    # 5. Copy tệp sang đường dẫn chính thức trên MinIO
    _, ext = os.path.splitext(temp_file_path)
    safe_filename = rfp_original_filename or f"rfp{ext}"
    object_key = f"projects/{str(project.id)}/request/{safe_filename}"
    try:
        storage.upload_file("rfp-requests", object_key, file_bytes, "application/octet-stream")
    except Exception as e:
        # Rollback project if file copy fails — KHÔNG xóa tệp tạm
        await db.delete(project)
        await db.commit()
        raise HTTPException(status_code=500, detail=f"Failed to copy RFP file: {str(e)}")

    project.rfp_file_minio_path = f"rfp-requests/{object_key}"
    await db.commit()
    await db.refresh(project)

    # 6. CHỈ xóa tệp tạm SAU KHI copy và commit DB thành công
    try:
        storage.delete_file(temp_bucket, temp_key)
    except Exception:
        pass  # Bỏ qua lỗi xóa tệp tạm

    # 7. Đẩy task Celery chạy bất đồng bộ trích xuất RFP
    try:
        from backend.worker.tasks import process_rfp_task
        process_rfp_task.delay(str(project.id))
    except Exception as e:
        print(f"Warning: Celery task could not be queued: {str(e)}")

    # Load customer relation for response serialization
    result = await db.execute(
        select(Project)
        .options(joinedload(Project.customer))
        .filter(Project.id == project.id)
    )
    project = result.scalars().first()
    return project

@router.get("/api/projects/{project_id}/requirements", response_model=List[RequirementResponse])
async def get_project_requirements(project_id: str, db: AsyncSession = Depends(get_db)):
    """Lấy danh sách các yêu cầu kỹ thuật của dự án, sắp xếp theo row_index."""
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")

    result = await db.execute(
        select(ProjectRequirement)
        .filter(ProjectRequirement.project_id == proj_uuid)
        .order_by(ProjectRequirement.row_index.asc())
    )
    requirements = result.scalars().all()
    return requirements

@router.post("/api/requirements/{requirement_id}/approve", response_model=RequirementResponse)
async def approve_requirement(requirement_id: str, db: AsyncSession = Depends(get_db)):
    """Phê duyệt yêu cầu thầu (chuyển trạng thái dòng thành APPROVED)."""
    try:
        req_uuid = uuid.UUID(requirement_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid requirement UUID format")

    result = await db.execute(select(ProjectRequirement).filter(ProjectRequirement.id == req_uuid))
    req = result.scalars().first()
    if not req:
        raise HTTPException(status_code=404, detail="Requirement not found")

    req.approval_status = "APPROVED"
    await db.commit()
    await db.refresh(req)
    return req

@router.post("/api/requirements/{requirement_id}/reject", response_model=RequirementResponse)
async def reject_requirement(requirement_id: str, db: AsyncSession = Depends(get_db)):
    """Từ chối yêu cầu thầu (khôi phục trạng thái từ lịch sử phiên bản gần nhất)."""
    try:
        req_uuid = uuid.UUID(requirement_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid requirement UUID format")

    # Lấy thông tin dòng yêu cầu
    result = await db.execute(select(ProjectRequirement).filter(ProjectRequirement.id == req_uuid))
    req = result.scalars().first()
    if not req:
        raise HTTPException(status_code=404, detail="Requirement not found")

    # Lấy lịch sử gần nhất (theo version_number giảm dần)
    history_result = await db.execute(
        select(RequirementHistory)
        .filter(RequirementHistory.requirement_id == req_uuid)
        .order_by(RequirementHistory.version_number.desc())
    )
    last_history = history_result.scalars().first()

    if last_history:
        # Phục hồi dữ liệu từ bản ghi lịch sử
        req.compliance_status = last_history.compliance_status
        req.approval_status = last_history.approval_status
        req.response_text = last_history.response_text
        req.current_version = last_history.version_number
        
        # Xóa bản ghi lịch sử vừa khôi phục để tránh trùng lặp stack lịch sử
        await db.delete(last_history)
    else:
        # Nếu chưa từng sửa đổi (không có lịch sử), reset về trạng thái ban đầu của version 1
        req.compliance_status = None
        req.approval_status = "PENDING"
        req.response_text = None
        req.current_version = 1

    await db.commit()
    await db.refresh(req)
    return req

@router.post("/api/projects/{project_id}/chat", response_model=ChatResponse)
async def chat_interaction(project_id: str, payload: ChatRequest, db: AsyncSession = Depends(get_db)):
    """Chatbot tương tác nhận lệnh sửa đổi dòng và cập nhật trạng thái dòng thành PENDING_REVIEW."""
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")

    message = payload.message.strip()
    
    # Phân tích lệnh chat: ví dụ "Sửa dòng 1 thành NO - Không hỗ trợ SSO"
    # Hoặc "Dòng số 5 thành MAYBE - Đang phát triển"
    # Pattern: khớp "dòng X" hoặc "dòng số X" hoặc "row X" (không phân biệt chữ hoa thường)
    match_row = re.search(r'(?:dòng số|dòng|row)\s*(\d+)', message, re.IGNORECASE)
    
    if not match_row:
        return ChatResponse(
            success=False,
            message="Tôi không tìm thấy số dòng cụ thể cần sửa trong tin nhắn. Vui lòng thử lại với mẫu: 'Sửa dòng [số] thành [Compliance] - [Giải trình]'"
        )
        
    row_index = int(match_row.group(1))

    # Tìm requirement ứng với dự án và row_index
    req_result = await db.execute(
        select(ProjectRequirement)
        .filter(ProjectRequirement.project_id == proj_uuid, ProjectRequirement.row_index == row_index)
    )
    req = req_result.scalars().first()
    if not req:
        return ChatResponse(
            success=False,
            message=f"Không tìm thấy dòng số {row_index} trong dự án này."
        )

    # Phân tích phần nội dung sau chữ "thành"
    # Ví dụ: "thành NO - Không hỗ trợ" hoặc "thành YES"
    match_content = re.split(r'\bthành\b', message, flags=re.IGNORECASE)
    if len(match_content) < 2:
        return ChatResponse(
            success=False,
            message=f"Vui lòng chỉ rõ nội dung sửa đổi sau từ khóa 'thành'. Ví dụ: 'Sửa dòng {row_index} thành YES - Mô tả'"
        )

    content_part = match_content[1].strip()
    
    # Tách compliance_status và response_text bằng dấu gạch ngang '-' hoặc dấu cách đầu tiên
    status_candidate = ""
    response_candidate = ""
    
    if '-' in content_part:
        parts = content_part.split('-', 1)
        status_candidate = parts[0].strip()
        response_candidate = parts[1].strip()
    else:
        # Tách từ đầu tiên
        parts = content_part.split(None, 1)
        status_candidate = parts[0].strip()
        if len(parts) > 1:
            response_candidate = parts[1].strip()

    # Chuẩn hóa Compliance Status (ví dụ YES, NO, MAYBE, APPROVED, PENDING_REVIEW, vv.)
    status_candidate_upper = status_candidate.upper()
    
    # 1. Lưu trạng thái hiện tại vào lịch sử RequirementHistory
    history = RequirementHistory(
        requirement_id=req.id,
        version_number=req.current_version,
        compliance_status=req.compliance_status or "None",
        approval_status=req.approval_status,
        response_text=req.response_text or "",
        requirement_spec=req.requirement_spec,
        bid_spec=req.bid_spec,
        reference_text=req.reference_text,
        processing_log=req.processing_log,
        updated_by="User"
    )
    db.add(history)

    # 2. Cập nhật dòng yêu cầu thầu mới, đặt approval_status thành PENDING
    req.compliance_status = status_candidate_upper
    req.approval_status = "PENDING"
    req.response_text = response_candidate if response_candidate else f"[{status_candidate_upper}] Đã cập nhật"
    req.current_version += 1

    await db.commit()
    
    # Broadcast cập nhật qua websocket ở đây nếu có hệ thống Pub/Sub, hoặc qua state polling
    return ChatResponse(
        success=True,
        message=f"Đã đề xuất thay đổi dòng số {row_index} sang trạng thái {status_candidate_upper} (chờ duyệt)."
    )

@router.post("/api/projects/{project_id}/finalize")
async def finalize_project(project_id: str, db: AsyncSession = Depends(get_db)):
    """Chốt kết quả dự án thầu, thực thi cơ chế ghi đè in-place và tạo tệp tin kết quả + ZIP tham chiếu trên MinIO."""
    import zipfile
    from backend.database.models import RequirementReference, VendorDocument

    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")

    result = await db.execute(select(Project).filter(Project.id == proj_uuid))
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # 1. Chuyển trạng thái dự án sang APPROVED tạm thời
    project.status = "APPROVED"
    await db.commit()
    await db.refresh(project)

    # Sử dụng SyncSessionLocal và InPlaceOverwriter đồng bộ
    sync_db = SyncSessionLocal()
    try:
        storage = MinIOStorage(
            endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
            access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
            secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
            secure=False
        )
        
        # 2. Ghi đè in-place câu trả lời vào file RFP gốc
        overwriter = InPlaceOverwriter(db=sync_db, storage_client=storage)
        overwriter.overwrite_project_file(str(project.id))
        
        # Đồng bộ lại DB cho project trong sync_db để lấy result_file_minio_path
        sync_project = sync_db.query(Project).filter(Project.id == project.id).first()
        if not sync_project:
            raise ValueError("Project not found in sync session")
        
        # 3. Gom và đóng gói ZIP tài liệu tham chiếu hãng
        ref_records = (
            sync_db.query(RequirementReference)
            .join(ProjectRequirement)
            .filter(ProjectRequirement.project_id == project.id)
            .all()
        )
        unique_doc_ids = list(set(ref.vendor_document_id for ref in ref_records))
        unique_docs = (
            sync_db.query(VendorDocument)
            .filter(VendorDocument.id.in_(unique_doc_ids))
            .all()
        )

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            # Ghi file đáp ứng thầu vào thư mục gốc của file ZIP
            if sync_project.result_file_minio_path:
                res_parts = sync_project.result_file_minio_path.split("/", 1)
                res_bucket = res_parts[0]
                res_key = res_parts[1]
                res_bytes = storage.download_file(res_bucket, res_key)
                
                _, ext = os.path.splitext(res_key)
                safe_proj_name = re.sub(r'[^a-zA-Z0-9_\- ]+', '_', project.name)
                zip_file.writestr(f"{safe_proj_name}{ext}", res_bytes)
            
            # Ghi các tài liệu đặc tả của hãng vào thư mục references/
            for doc in unique_docs:
                try:
                    if doc.minio_path and "/" in doc.minio_path:
                        doc_parts = doc.minio_path.split("/", 1)
                        doc_bucket = doc_parts[0]
                        doc_key = doc_parts[1]
                        doc_bytes = storage.download_file(doc_bucket, doc_key)
                        zip_file.writestr(f"references/{doc.document_name}", doc_bytes)
                except Exception as doc_err:
                    print(f"Warning: Failed to add vendor doc {doc.document_name} to ZIP: {doc_err}")

        # 4. Tải tệp ZIP lên MinIO bucket rfp-results
        zip_key = f"projects/{str(project.id)}/result/{str(project.id)}_references.zip"
        storage.upload_file("rfp-results", zip_key, zip_buffer.getvalue(), "application/zip")

        # Cập nhật kết quả vào database chính
        sync_project.zip_file_minio_path = f"rfp-results/{zip_key}"
        sync_project.status = "COMPLETED"
        if sync_project.created_at:
            delta = datetime.utcnow() - sync_project.created_at
            sync_project.elapsed_time_seconds = int(delta.total_seconds())
        sync_db.commit()

        # Reload thông tin project từ database async
        await db.refresh(project)
        
    except Exception as e:
        project.status = "FAILED"
        await db.commit()
        raise HTTPException(status_code=500, detail=f"Error running in-place overwriter or ZIP packaging: {str(e)}")
    finally:
        sync_db.close()

    return {
        "success": True,
        "message": "Project finalized, response document and references ZIP generated successfully.",
        "result_file_minio_path": project.result_file_minio_path,
        "zip_file_minio_path": project.zip_file_minio_path
    }



@router.patch("/api/requirements/{requirement_id}", response_model=RequirementResponse)
async def update_requirement(
    requirement_id: str, 
    payload: RequirementUpdateRequest, 
    db: AsyncSession = Depends(get_db)
):
    """Cập nhật trực tiếp trạng thái đáp ứng và giải trình của một yêu cầu thầu."""
    try:
        req_uuid = uuid.UUID(requirement_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid requirement UUID format")

    result = await db.execute(select(ProjectRequirement).filter(ProjectRequirement.id == req_uuid))
    req = result.scalars().first()
    if not req:
        raise HTTPException(status_code=404, detail="Requirement not found")

    # 1. Lưu bản ghi cũ vào lịch sử
    history = RequirementHistory(
        requirement_id=req.id,
        version_number=req.current_version,
        compliance_status=req.compliance_status or "None",
        approval_status=req.approval_status,
        response_text=req.response_text or "",
        requirement_spec=req.requirement_spec,
        bid_spec=req.bid_spec,
        reference_text=req.reference_text,
        processing_log=req.processing_log,
        updated_by="User (Manual Edit)"
    )
    db.add(history)

    # 2. Cập nhật bản ghi mới
    req.compliance_status = payload.compliance_status
    if payload.response_text is not None:
        req.response_text = payload.response_text
    if payload.requirement_spec is not None:
        req.requirement_spec = payload.requirement_spec
    if payload.bid_spec is not None:
        req.bid_spec = payload.bid_spec
    if payload.reference_text is not None:
        req.reference_text = payload.reference_text
    req.approval_status = "PENDING"  # Trở lại trạng thái chờ duyệt
    req.current_version += 1

    await db.commit()
    await db.refresh(req)
    return req


@router.post("/api/requirements/{requirement_id}/contribute-knowledge")
async def contribute_knowledge(
    requirement_id: str,
    payload: ContributeKnowledgeRequest,
    db: AsyncSession = Depends(get_db)
):
    """Đóng góp ý kiến/comment của dòng yêu cầu thầu vào cơ sở tri thức Hindsight."""
    try:
        req_uuid = uuid.UUID(requirement_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid requirement UUID format")

    result = await db.execute(
        select(ProjectRequirement)
        .options(joinedload(ProjectRequirement.project).joinedload(Project.customer))
        .filter(ProjectRequirement.id == req_uuid)
    )
    req = result.scalars().first()
    if not req:
        raise HTTPException(status_code=404, detail="Requirement not found")

    # Xác định bank_id dựa trên target_bank
    from backend.services.hindsight_client import HindsightClient, get_bank_id_for_vendor
    hindsight = HindsightClient()
    
    if payload.target_bank == 'customer':
        if not req.project or not req.project.customer:
            raise HTTPException(status_code=400, detail="Dự án không có khách hàng tương ứng")
        from backend.api.customers import get_bank_id_for_customer
        bank_id = get_bank_id_for_customer(req.project.customer.name)
        source_desc = f"Khách hàng {req.project.customer.name}"
    elif payload.target_bank == 'vendor':
        if not req.project or not req.project.target_vendor:
            raise HTTPException(status_code=400, detail="Dự án không chỉ định hãng sản xuất")
        bank_id = get_bank_id_for_vendor(req.project.target_vendor)
        source_desc = f"Hãng {req.project.target_vendor}"
    else:
        bank_id = "bank-experience"
        source_desc = "Kinh nghiệm chung"

    # Thêm tri thức vào Hindsight
    doc_id = f"manual-contribution-{str(uuid.uuid4())[:8]}.md"
    content = (
        f"# Đóng góp tri thức thủ công\n"
        f"**Yêu cầu thầu gốc:** {req.requirement_text}\n"
        f"**Trạng thái đáp ứng:** {req.compliance_status}\n"
        f"**Tri thức đóng góp:** {payload.comment_text}\n"
        f"**Nguồn:** {source_desc}\n"
    )
    
    metadata = {
        "requirement_id": requirement_id,
        "source": "manual_contribution",
        "timestamp": datetime.utcnow().isoformat()
    }
    
    try:
        hindsight.add_memory(bank_id, content, doc_id, metadata)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Không thể đóng góp tri thức vào Hindsight: {str(e)}")

    # Ghi nhận vào nhật ký kiểm toán hệ thống
    from backend.database.models import SystemAuditLog
    audit_log = SystemAuditLog(
        event_type="KNOWLEDGE_CONTRIBUTED",
        severity="INFO",
        message=f"Kỹ sư đã đóng góp một tri thức mới vào bank '{bank_id}' từ dòng yêu cầu #{req.row_index}",
        details={
            "requirement_id": requirement_id,
            "bank_id": bank_id,
            "document_id": doc_id,
            "content_preview": payload.comment_text[:200]
        }
    )
    db.add(audit_log)
    await db.commit()

    return {"success": True, "message": f"Đã đóng góp tri thức thành công vào bank '{bank_id}'."}





class ProjectRenameRequest(BaseModel):
    name: str


@router.post("/api/projects/{project_id}/stop", response_model=ProjectResponse)
async def stop_project_processing(project_id: str, db: AsyncSession = Depends(get_db)):
    """Dừng xử lý phân tích dự án thầu."""
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")

    result = await db.execute(
        select(Project)
        .options(joinedload(Project.customer))
        .filter(Project.id == proj_uuid)
    )
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if project.status != "PROCESSING":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot stop project in status '{project.status}'"
        )

    project.status = "STOPPED"
    await db.commit()
    await db.refresh(project)
    return project


@router.post("/api/projects/{project_id}/reprocess", response_model=ProjectResponse)
async def reprocess_project(project_id: str, db: AsyncSession = Depends(get_db)):
    """Xóa kết quả cũ và chạy lại toàn bộ bước xử lý phân tích RFP."""
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")

    result = await db.execute(
        select(Project)
        .options(joinedload(Project.customer))
        .filter(Project.id == proj_uuid)
    )
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if project.status == "PROCESSING":
        raise HTTPException(status_code=400, detail="Dự án đang xử lý, hãy dừng trước khi chạy lại.")

    if not project.rfp_file_minio_path:
        raise HTTPException(status_code=400, detail="Dự án không có tệp RFP để xử lý.")

    # 1. Xóa toàn bộ requirements cũ (cascade xóa history + references)
    await db.execute(
        delete(ProjectRequirement).where(ProjectRequirement.project_id == proj_uuid)
    )

    # 1b. Xóa các file cũ của project trong Minio (nếu có)
    storage = MinIOStorage(
        endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
        access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
        secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
        secure=False
    )
    if project.result_file_minio_path:
        parts = project.result_file_minio_path.split("/", 1)
        if len(parts) == 2:
            try:
                storage.delete_file(parts[0], parts[1])
            except Exception as e:
                print(f"Warning: failed to delete result file from minio: {e}")
    if project.zip_file_minio_path:
        parts = project.zip_file_minio_path.split("/", 1)
        if len(parts) == 2:
            try:
                storage.delete_file(parts[0], parts[1])
            except Exception as e:
                print(f"Warning: failed to delete zip file from minio: {e}")

    # 2. Reset counters & status & costs
    project.status = "PROCESSING"
    project.total_rows = 0
    project.processed_rows = 0
    project.elapsed_time_seconds = None
    project.api_cost = 0.0
    project.api_cost_llm = 0.0
    project.api_cost_embedding = 0.0
    project.api_cost_rerank = 0.0
    project.result_file_minio_path = None
    project.zip_file_minio_path = None

    await db.commit()
    
    # Re-fetch project with customer joined load to prevent lazy-load MissingGreenlet errors
    refreshed_result = await db.execute(
        select(Project)
        .options(joinedload(Project.customer))
        .filter(Project.id == proj_uuid)
    )
    project = refreshed_result.scalars().first()

    # 3. Kích hoạt Celery task mới
    try:
        from backend.worker.tasks import process_rfp_task
        process_rfp_task.delay(str(project.id))
    except Exception as e:
        print(f"Warning: Celery task could not be queued: {str(e)}")

    return project


@router.patch("/api/projects/{project_id}/rename", response_model=ProjectResponse)
async def rename_project(project_id: str, payload: ProjectRenameRequest, db: AsyncSession = Depends(get_db)):
    """Sửa tên dự án thầu."""
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")

    result = await db.execute(
        select(Project)
        .options(joinedload(Project.customer))
        .filter(Project.id == proj_uuid)
    )
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    project.name = payload.name
    await db.commit()
    await db.refresh(project)
    return project


@router.delete("/api/projects/{project_id}")
async def delete_project(project_id: str, db: AsyncSession = Depends(get_db)):
    """Xóa dự án thầu và toàn bộ tài liệu liên quan."""
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")

    result = await db.execute(select(Project).filter(Project.id == proj_uuid))
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Xóa các tệp liên quan trong MinIO
    try:
        storage = MinIOStorage(
            endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
            access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
            secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
            secure=False
        )
        for filepath in [project.rfp_file_minio_path, project.result_file_minio_path, project.zip_file_minio_path]:
            if filepath and "/" in filepath:
                bucket, key = filepath.split("/", 1)
                try:
                    storage.delete_file(bucket, key)
                except Exception as file_err:
                    print(f"Warning: Failed to delete file {filepath} from MinIO: {str(file_err)}")
    except Exception as e:
        print(f"Warning: Failed to clean up storage files: {str(e)}")

    # Xóa bản ghi trong DB (sẽ tự động cascade delete các bản ghi con)
    await db.delete(project)
    await db.commit()

    return {"status": "deleted", "message": "Xóa dự án thầu thành công"}


@router.get("/api/projects/{project_id}/download/result")
async def download_project_result(project_id: str, db: AsyncSession = Depends(get_db)):
    """Tải trực tiếp tệp tin kết quả thầu (Word/Excel) đã ghi đè in-place."""
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")

    result = await db.execute(select(Project).filter(Project.id == proj_uuid))
    project = result.scalars().first()
    if not project or not project.result_file_minio_path:
        raise HTTPException(status_code=404, detail="File result not found or project not finalized")

    storage = MinIOStorage(
        endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
        access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
        secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
        secure=False
    )

    parts = project.result_file_minio_path.split("/", 1)
    bucket = parts[0]
    key = parts[1]

    file_bytes = storage.download_file(bucket, key)
    _, ext = os.path.splitext(key)
    safe_proj_name = re.sub(r'[^a-zA-Z0-9_\- ]+', '_', project.name)

    return StreamingResponse(
        io.BytesIO(file_bytes),
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename={safe_proj_name}{ext}"}
    )


@router.get("/api/projects/{project_id}/download/zip")
async def download_project_zip(project_id: str, db: AsyncSession = Depends(get_db)):
    """Tải trực tiếp tệp tin ZIP chứa file đáp án và các tài liệu hãng tham chiếu."""
    try:
        proj_uuid = uuid.UUID(project_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid project UUID format")

    result = await db.execute(select(Project).filter(Project.id == proj_uuid))
    project = result.scalars().first()
    if not project or not project.zip_file_minio_path:
        raise HTTPException(status_code=404, detail="ZIP file not found or project not finalized")

    storage = MinIOStorage(
        endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
        access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
        secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
        secure=False
    )

    parts = project.zip_file_minio_path.split("/", 1)
    bucket = parts[0]
    key = parts[1]

    file_bytes = storage.download_file(bucket, key)
    safe_proj_name = re.sub(r'[^a-zA-Z0-9_\- ]+', '_', project.name)

    return StreamingResponse(
        io.BytesIO(file_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={safe_proj_name}_references.zip"}
    )


@router.get("/api/dashboard/stats")
async def get_dashboard_stats(db: AsyncSession = Depends(get_db)):
    """Lấy số liệu KPIs động hiển thị trên Dashboard chính."""
    # 1. Tổng số dự án
    total_projects = await db.scalar(select(func.count(Project.id))) or 0
    # 2. Số dự án đang chạy
    running_projects = await db.scalar(select(func.count(Project.id)).filter(Project.status == "PROCESSING")) or 0
    # 3. Thời gian xử lý trung bình (của các dự án COMPLETED)
    completed_projects = await db.execute(
        select(Project.elapsed_time_seconds)
        .filter(Project.status == "COMPLETED", Project.elapsed_time_seconds.isnot(None))
    )
    elapsed_times = completed_projects.scalars().all()
    avg_time_seconds = sum(elapsed_times) / len(elapsed_times) if elapsed_times else 0.0
    avg_time_hours = avg_time_seconds / 3600.0
    # 4. Chi phí API thực tế
    total_cost = await db.scalar(select(func.sum(Project.api_cost))) or 0.0
    total_llm = await db.scalar(select(func.sum(Project.api_cost_llm))) or 0.0
    total_emb = await db.scalar(select(func.sum(Project.api_cost_embedding))) or 0.0
    total_rerank = await db.scalar(select(func.sum(Project.api_cost_rerank))) or 0.0

    return {
        "total_projects": total_projects,
        "running_projects": running_projects,
        "average_processing_time": float(avg_time_hours),
        "total_api_cost": float(total_cost),
        "total_api_cost_llm": float(total_llm),
        "total_api_cost_embedding": float(total_emb),
        "total_api_cost_rerank": float(total_rerank)
    }


@router.post("/api/chat/global", response_model=ChatResponse)
async def global_chat(payload: ChatRequest, db: AsyncSession = Depends(get_db)):
    """Global chatbot to query knowledge across Hindsight memory banks."""
    message = payload.message.strip()
    if not message:
        return ChatResponse(success=False, message="Nội dung câu hỏi không được trống.")

    from backend.database.models import VendorDocument, Customer
    from backend.services.hindsight_client import HindsightClient, get_bank_id_for_vendor
    from backend.api.customers import get_bank_id_for_customer
    
    hindsight = HindsightClient()
    
    # 1. Lấy danh sách hãng
    vendors_res = await db.execute(select(VendorDocument.vendor_name).distinct())
    vendors = [r[0] for r in vendors_res.all()]
    
    # 2. Lấy danh sách khách hàng
    customers_res = await db.execute(select(Customer.name).distinct())
    customers = [r[0] for r in customers_res.all()]
    
    # Xây dựng danh sách các bank ID để truy vấn
    banks_to_query = []
    matched_banks = []
    message_lower = message.lower()
    
    for v in vendors:
        v_bank = get_bank_id_for_vendor(v)
        if v.lower() in message_lower:
            matched_banks.append((v_bank, f"Hãng {v}"))
        else:
            banks_to_query.append((v_bank, f"Hãng {v}"))
            
    for c in customers:
        c_bank = get_bank_id_for_customer(c)
        if c.lower() in message_lower:
            matched_banks.append((c_bank, f"Khách hàng {c}"))
        else:
            banks_to_query.append((c_bank, f"Khách hàng {c}"))
            
    # Thêm bank kinh nghiệm chung
    banks_to_query.append(("bank-experience", "Kinh nghiệm chung"))
    
    # Ưu tiên các bank khớp từ khóa lên đầu
    all_banks = matched_banks + banks_to_query
    
    # 3. Truy vấn Hindsight Recall
    recall_results = []
    for bank_id, bank_label in all_banks:
        try:
            url = f"{hindsight.base_url}/v1/default/banks/{bank_id}/memories/recall"
            headers = {
                "Authorization": f"Bearer {hindsight.api_key}",
                "Content-Type": "application/json"
            }
            req_payload = {
                "query": message,
                "prefer_observations": True,
                "include": {"chunks": {}}
            }
            import urllib.request
            import json
            data_bytes = json.dumps(req_payload).encode('utf-8')
            req = urllib.request.Request(url, data=data_bytes, headers=headers, method="POST")
            
            with urllib.request.urlopen(req) as response:
                res_data = json.loads(response.read().decode('utf-8'))
                b_results = res_data.get("results", [])
                for r in b_results:
                    recall_results.append((r, bank_label))
        except Exception:
            continue

    # 4. Tổng hợp câu trả lời
    if not recall_results:
        return ChatResponse(
            success=True,
            message="Tôi đã tìm kiếm trong toàn bộ cơ sở tri thức (Hãng sản xuất và Khách hàng) nhưng không tìm thấy thông tin nào phù hợp với câu hỏi của bạn. Vui lòng thử diễn đạt lại hoặc tải thêm tài liệu hãng lên hệ thống."
        )
        
    intro = f"Dưới đây là các tri thức tôi tìm thấy liên quan đến câu hỏi của bạn:\n\n"
    formatted_sources = []
    
    # Lấy top 5 kết quả tốt nhất
    for idx, (item, source_label) in enumerate(recall_results[:5]):
        text = item.get("text", "")
        doc_id = item.get("document_id", "Tài liệu không tên")
        formatted_sources.append(
            f"**[{idx + 1}] Nguồn từ {source_label} ({doc_id}):**\n"
            f"> {text}\n"
        )
        
    final_message = intro + "\n".join(formatted_sources)
    return ChatResponse(success=True, message=final_message)


@router.get("/api/projects/{project_id}/glossary", response_model=List[GlossaryTermResponse])
async def get_project_glossary(
    project_id: uuid.UUID,
    db: AsyncSession = Depends(get_db)
):
    """Lấy danh sách từ điển của dự án (từ điển đã duyệt + đề xuất của dự án hiện tại)."""
    result = await db.execute(
        select(DictionaryTerm)
        .filter(
            (DictionaryTerm.project_id == project_id) | 
            (DictionaryTerm.is_approved == True)
        )
        .order_by(DictionaryTerm.vietnamese_term)
    )
    terms = result.scalars().all()
    return terms


@router.post("/api/projects/{project_id}/glossary/save", response_model=GlossaryTermResponse)
async def save_glossary_term(
    project_id: uuid.UUID,
    payload: SaveGlossaryTermRequest,
    db: AsyncSession = Depends(get_db)
):
    """Lưu hoặc cập nhật bản dịch tiếng Anh của từ khóa."""
    result = await db.execute(
        select(DictionaryTerm).filter(DictionaryTerm.vietnamese_term == payload.vietnamese_term)
    )
    term = result.scalars().first()
    if term:
        term.english_translation = payload.english_translation
        # Nếu chưa được duyệt thì gán thuộc về project hiện tại
        if not term.is_approved:
            term.project_id = project_id
    else:
        term = DictionaryTerm(
            project_id=project_id,
            vietnamese_term=payload.vietnamese_term,
            english_translation=payload.english_translation,
            is_approved=False
        )
        db.add(term)
    await db.commit()
    await db.refresh(term)
    return term


@router.post("/api/projects/{project_id}/glossary/approve")
async def approve_glossary_terms(
    project_id: uuid.UUID,
    payload: ApproveGlossaryTermsRequest,
    db: AsyncSession = Depends(get_db)
):
    """Duyệt danh sách từ khóa đề xuất để nâng lên cấp toàn cục."""
    for term_id in payload.term_ids:
        result = await db.execute(
            select(DictionaryTerm).filter(DictionaryTerm.id == term_id)
        )
        term = result.scalars().first()
        if term:
            term.is_approved = True
            term.project_id = None
    await db.commit()
    return {"success": True}


@router.post("/api/projects/{project_id}/rerun")
async def rerun_project_analysis(
    project_id: uuid.UUID,
    db: AsyncSession = Depends(get_db)
):
    """Xóa kết quả cũ và kích hoạt Celery phân tích lại dự án."""
    result = await db.execute(
        select(Project).filter(Project.id == project_id)
    )
    project = result.scalars().first()
    if not project:
         raise HTTPException(status_code=404, detail="Project not found")

    # 1. Xóa các requirement và history/reference liên quan
    req_ids_result = await db.execute(
        select(ProjectRequirement.id).filter(ProjectRequirement.project_id == project_id)
    )
    req_ids = req_ids_result.scalars().all()

    if req_ids:
        # Delete requirement history
        await db.execute(
            delete(RequirementHistory).filter(RequirementHistory.requirement_id.in_(req_ids))
        )
        # Delete references
        await db.execute(
            delete(RequirementReference).filter(RequirementReference.requirement_id.in_(req_ids))
        )
        # Delete project requirements
        await db.execute(
            delete(ProjectRequirement).filter(ProjectRequirement.id.in_(req_ids))
        )

    # 2. Reset project state
    storage = MinIOStorage(
        endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
        access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
        secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
        secure=False
    )
    if project.result_file_minio_path:
        parts = project.result_file_minio_path.split("/", 1)
        if len(parts) == 2:
            try:
                storage.delete_file(parts[0], parts[1])
            except Exception as e:
                print(f"Warning: failed to delete result file from minio: {e}")
    if project.zip_file_minio_path:
        parts = project.zip_file_minio_path.split("/", 1)
        if len(parts) == 2:
            try:
                storage.delete_file(parts[0], parts[1])
            except Exception as e:
                print(f"Warning: failed to delete zip file from minio: {e}")

    project.status = "PROCESSING"
    project.processed_rows = 0
    project.elapsed_time_seconds = None
    project.api_cost = 0.0
    project.api_cost_llm = 0.0
    project.api_cost_embedding = 0.0
    project.api_cost_rerank = 0.0
    project.result_file_minio_path = None
    project.zip_file_minio_path = None

    await db.commit()

    # 3. Kích hoạt Celery task chạy lại
    from backend.worker.tasks import process_rfp_task
    process_rfp_task.delay(str(project_id))

    return {"success": True}


