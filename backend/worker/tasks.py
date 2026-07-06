import os
import io
import uuid
from docx import Document
from openpyxl import load_workbook
from backend.worker.celery_app import celery_app
from backend.database.config import SyncSessionLocal
from backend.database.models import Project, ProjectRequirement
from backend.storage.minio_client import MinIOStorage

def detect_columns(headers: list[str]) -> tuple[int, int, int]:
    """Tìm chỉ số cột tương ứng cho: Requirement, Compliance Status, Response.
    
    Sử dụng từ khóa Heuristics phổ biến trong cả tiếng Anh và tiếng Việt.
    """
    req_col, status_col, resp_col = -1, -1, -1
    for idx, h in enumerate(headers):
        h_lower = h.lower()
        if any(word in h_lower for word in ["yêu cầu", "requirement", "mô tả", "description", "nội dung"]):
            if req_col == -1:
                req_col = idx
        elif any(word in h_lower for word in ["đáp ứng", "compliance", "khả năng", "status", "kết quả"]):
            if status_col == -1:
                status_col = idx
        elif any(word in h_lower for word in ["giải trình", "giải thích", "giải", "thuyết minh", "ý kiến", "response", "explanation", "chi tiết", "phản hồi", "note"]):
            if resp_col == -1:
                resp_col = idx
    
    # Gán giá trị mặc định nếu heuristics không quét ra
    if req_col == -1:
        req_col = 0 if len(headers) > 0 else -1
    if status_col == -1:
        status_col = 1 if len(headers) > 1 else -1
    if resp_col == -1:
        resp_col = 2 if len(headers) > 2 else -1
        
    return req_col, status_col, resp_col

@celery_app.task(name="backend.worker.tasks.process_rfp_task")
def process_rfp_task(project_id: str) -> None:
    """Tải tệp RFP từ MinIO, tách thành danh sách dòng yêu cầu kèm tọa độ metadata."""
    db = SyncSessionLocal()
    try:
        # Ép kiểu UUID tương thích SQLite
        proj_uuid = uuid.UUID(project_id) if isinstance(project_id, str) else project_id
        
        # 1. Lấy thông tin dự án
        project = db.query(Project).filter(Project.id == proj_uuid).first()
        if not project:
            return

        # 2. Khởi tạo MinIO storage client để tải tệp tin
        storage = MinIOStorage(
            endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
            access_key=os.getenv("MINIO_ACCESS_KEY"),
            secret_key=os.getenv("MINIO_SECRET_KEY"),
            secure=False
        )

        if not project.rfp_file_minio_path or "/" not in project.rfp_file_minio_path:
            raise ValueError(f"Invalid RFP MinIO path: {project.rfp_file_minio_path}")
            
        bucket, key = project.rfp_file_minio_path.split("/", 1)
        file_bytes = storage.download_file(bucket, key)

        # 3. Đọc cấu hình bản đồ cột (nếu có)
        col_mapping = project.column_mapping or {}

        # 4. Phân tách dòng yêu cầu thầu & Trích xuất tọa độ
        _, ext = os.path.splitext(project.rfp_file_minio_path)
        ext = ext.lower()

        requirements_data = []

        if ext == ".docx":
            doc = Document(io.BytesIO(file_bytes))
            has_table_requirements = False
            
            # Quét tất cả các bảng biểu
            for t_idx, table in enumerate(doc.tables):
                if not table.rows:
                    continue

                # Kiểm tra cấu hình skip và cột tùy biến
                table_key = f"table_{t_idx}"
                table_config = col_mapping.get(table_key, {})
                if table_config.get("skip", False):
                    continue

                # Đọc hàng 0 làm tiêu đề cột
                headers = [cell.text.strip() for cell in table.rows[0].cells]

                # Sử dụng cột từ cấu hình nếu có, nếu không fallback heuristics
                if table_config and "req_col" in table_config:
                    req_col = table_config["req_col"]
                    status_col = table_config.get("status_col", -1)
                    resp_col = table_config.get("resp_col", -1)
                else:
                    req_col, status_col, resp_col = detect_columns(headers)
                
                if req_col != -1 and req_col < len(headers):
                    for r_idx in range(1, len(table.rows)):
                        try:
                            cell_val = table.cell(r_idx, req_col).text.strip()
                        except Exception:
                            continue
                        if cell_val:
                            spec_val = ""
                            if resp_col != -1 and resp_col < len(table.rows[r_idx].cells):
                                spec_val = table.cell(r_idx, resp_col).text.strip()

                            requirements_data.append({
                                "text": cell_val,
                                "requirement_spec": spec_val,
                                "sheet_name": None,
                                "table_index": t_idx,
                                "coordinate_metadata": {
                                    "type": "table",
                                    "table_index": t_idx,
                                    "row_index": r_idx,
                                    "req_col": req_col,
                                    "status_col": status_col,
                                    "resp_col": resp_col
                                }
                            })
                            has_table_requirements = True
                

            
            # Nếu không tìm thấy bảng nào, fallback sang paragraphs
            if not has_table_requirements:
                for p_idx, p in enumerate(doc.paragraphs):
                    text = p.text.strip()
                    if text:
                        requirements_data.append({
                            "text": text,
                            "sheet_name": None,
                            "table_index": None,
                            "coordinate_metadata": {
                                "type": "paragraph",
                                "paragraph_index": p_idx
                            }
                        })
                        
        elif ext in (".xlsx", ".xls"):
            wb = load_workbook(io.BytesIO(file_bytes))
            for sheet_name in wb.sheetnames:
                # Kiểm tra cấu hình skip và cột tùy biến
                sheet_key = f"sheet_{sheet_name}"
                sheet_config = col_mapping.get(sheet_key, {})
                if sheet_config.get("skip", False):
                    continue

                sheet = wb[sheet_name]
                if sheet.max_row is None or sheet.max_row < 1:
                    continue

                # Build bảng tra cứu ô gộp O(1)
                merged_lookup = {}
                try:
                    for merged_range in sheet.merged_cells.ranges:
                        top_left_value = sheet.cell(row=merged_range.min_row, column=merged_range.min_col).value
                        for r in range(merged_range.min_row, merged_range.max_row + 1):
                            for c in range(merged_range.min_col, merged_range.max_col + 1):
                                merged_lookup[(r, c)] = top_left_value
                except Exception as merge_err:
                    print(f"Warning: Failed to build merged cells lookup: {str(merge_err)}")
                
                headers = []
                max_col = sheet.max_column or 1
                for col in range(1, max_col + 1):
                    val = merged_lookup.get((1, col), sheet.cell(row=1, column=col).value)
                    headers.append(str(val).strip() if val is not None else "")

                # Sử dụng cột từ cấu hình nếu có, nếu không fallback heuristics
                if sheet_config and "req_col" in sheet_config:
                    req_col = sheet_config["req_col"]
                    status_col = sheet_config.get("status_col", -1)
                    resp_col = sheet_config.get("resp_col", -1)
                    # Cấu hình lưu chỉ số 0-based, openpyxl dùng 1-based
                    req_col_1 = req_col + 1 if req_col != -1 else -1
                    status_col_1 = status_col + 1 if status_col != -1 else -1
                    resp_col_1 = resp_col + 1 if resp_col != -1 else -1
                else:
                    req_col, status_col, resp_col = detect_columns(headers)
                    req_col_1 = req_col + 1 if req_col != -1 else -1
                    status_col_1 = status_col + 1 if status_col != -1 else -1
                    resp_col_1 = resp_col + 1 if resp_col != -1 else -1
                
                if req_col_1 != -1:
                    max_row = sheet.max_row or 1
                    for r_idx in range(2, max_row + 1):
                        val = merged_lookup.get((r_idx, req_col_1), sheet.cell(row=r_idx, column=req_col_1).value)
                        cell_val = str(val).strip() if val is not None else ""
                        if cell_val:
                            spec_val = ""
                            if resp_col_1 != -1:
                                spec_raw = merged_lookup.get((r_idx, resp_col_1), sheet.cell(row=r_idx, column=resp_col_1).value)
                                spec_val = str(spec_raw).strip() if spec_raw is not None else ""

                            requirements_data.append({
                                "text": cell_val,
                                "requirement_spec": spec_val,
                                "sheet_name": sheet_name,
                                "table_index": None,
                                "coordinate_metadata": {
                                    "type": "excel",
                                    "sheet_name": sheet_name,
                                    "row_index": r_idx,
                                    "req_col": req_col_1,
                                    "status_col": status_col_1,
                                    "resp_col": resp_col_1
                                }
                            })

        # Ghi nhận tổng số dòng yêu cầu thầu
        project.total_rows = len(requirements_data)
        db.commit()

        # 4. Lưu toàn bộ các thực thể ProjectRequirement thô vào Database trước
        created_requirements = []
        for idx, req_item in enumerate(requirements_data, start=1):
            requirement = ProjectRequirement(
                project_id=project.id,
                requirement_text=req_item["text"],
                requirement_spec=req_item.get("requirement_spec"),
                row_index=idx,
                sheet_name=req_item["sheet_name"],
                table_index=req_item["table_index"],
                coordinate_metadata=req_item["coordinate_metadata"],
                compliance_status="PENDING",
                approval_status="PENDING",
                response_text=None
            )
            db.add(requirement)
            created_requirements.append(requirement)
        
        db.commit()

        # Import AI Responder
        from backend.services.ai_responder import AIResponder
        from backend.services.hindsight_client import HindsightClient
        from concurrent.futures import ThreadPoolExecutor
        from backend.database.config import SyncSessionLocal as ThreadSessionLocal
        
        hindsight = HindsightClient()
        
        def process_single_requirement(req_id: str, req_vendor: str):
            thread_db = ThreadSessionLocal()
            try:
                responder = AIResponder(db=thread_db, hindsight_client=hindsight)
                responder.respond_to_requirement(req_id, req_vendor)
            finally:
                thread_db.close()

        # Chia lô tối đa 10 dòng
        chunk_size = 10
        is_stopped = False
        
        for i in range(0, len(created_requirements), chunk_size):
            db.refresh(project)
            if project.status == "STOPPED":
                is_stopped = True
                break
                
            chunk = created_requirements[i:i + chunk_size]
            tasks_list = []
            
            for req in chunk:
                # Determine specific vendor for this requirement
                req_vendor = project.target_vendor or "generic"
                if project.column_mapping:
                    mapping_key = None
                    if req.sheet_name:
                        mapping_key = f"sheet_{req.sheet_name}"
                    elif req.table_index is not None:
                        mapping_key = f"table_{req.table_index}"
                    else:
                        mapping_key = "virtual_default"
                    
                    if mapping_key and mapping_key in project.column_mapping:
                        category_config = project.column_mapping[mapping_key]
                        if category_config.get("vendor"):
                            req_vendor = category_config["vendor"]
                
                tasks_list.append((str(req.id), req_vendor))
                
            # Thực thi song song lô 10 yêu cầu
            with ThreadPoolExecutor(max_workers=chunk_size) as executor:
                futures = [executor.submit(process_single_requirement, req_id, vendor) for req_id, vendor in tasks_list]
                for fut in futures:
                    try:
                        fut.result()
                    except Exception as thread_err:
                        print(f"Error processing requirement thread: {str(thread_err)}")
                        
            # Cập nhật tiến độ dòng đã xử lý nguyên tử
            db.query(Project).filter(Project.id == project.id).update(
                {Project.processed_rows: Project.processed_rows + len(chunk)}
            )
            db.commit()
            db.expire(project, ['processed_rows'])
            
        if not is_stopped:
            project.status = "REVIEWING"
            db.commit()

    except Exception as e:
        db.rollback()
        try:
            proj_uuid = uuid.UUID(project_id) if isinstance(project_id, str) else project_id
            failed_project = db.query(Project).filter(Project.id == proj_uuid).first()
            if failed_project and failed_project.status != "STOPPED":
                failed_project.status = "FAILED"
                db.commit()
        except Exception:
            pass
        raise e
    finally:
        db.close()


@celery_app.task(name="backend.worker.tasks.reconcile_documents_task")
def reconcile_documents_task() -> None:
    """Hành động đối soát sâu chạy ngầm đối chiếu Hindsight và Postgres."""
    import hashlib
    from backend.database.models import VendorDocument
    from backend.services.vendor_ingestor import VendorDocumentIngestor
    from backend.services.hindsight_client import HindsightClient, get_bank_id_for_vendor
    from backend.services.audit_logger import log_audit_event_sync

    db = SyncSessionLocal()
    try:
        # Lấy tài liệu đang hoạt động
        documents = db.query(VendorDocument).filter(VendorDocument.is_archived == False).all()
        
        storage = MinIOStorage(
            endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
            access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
            secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
            secure=False
        )
        hindsight = HindsightClient()
        ingestor = VendorDocumentIngestor(db=db, storage_client=storage, hindsight_client=hindsight)
        
        for doc in documents:
            try:
                # 1. Đối soát file nhị phân trên MinIO
                if not doc.minio_path or "/" not in doc.minio_path:
                    continue
                bucket, key = doc.minio_path.split("/", 1)
                file_bytes = storage.download_file(bucket, key)
                actual_file_hash = hashlib.sha256(file_bytes).hexdigest()
                file_hash_mismatch = (actual_file_hash != doc.file_hash)
                
                # 2. Đối soát tri thức Hindsight
                bank_id = get_bank_id_for_vendor(doc.vendor_name)
                hindsight_missing = False
                content_hash_mismatch = False
                
                try:
                    hindsight_doc = hindsight.get_document(doc.hindsight_doc_id, bank_id)
                    hindsight_content_hash = hindsight_doc.get("content_hash")
                    if hindsight_content_hash and doc.content_hash and hindsight_content_hash != doc.content_hash:
                        content_hash_mismatch = True
                except Exception as e:
                    if "404" in str(e):
                        hindsight_missing = True
                    else:
                        raise
                
                # 3. Kích hoạt tự chữa lành (Self-Healing) nếu lệch hoặc mất
                if file_hash_mismatch or hindsight_missing or content_hash_mismatch:
                    # Tạm thời chuyển is_archived = True để ingest_document tạo record mới mà không bị chặn bởi trùng lặp
                    doc.is_archived = True
                    db.commit()
                    
                    new_doc_id = ingestor.ingest_document(
                        vendor_name=doc.vendor_name,
                        document_name=doc.document_name,
                        file_data=file_bytes
                    )
                    
                    # Cập nhật hindsight_doc_id mới cho bản ghi ban đầu
                    new_doc_rec = db.query(VendorDocument).filter(VendorDocument.id == new_doc_id).first()
                    if new_doc_rec:
                        doc.hindsight_doc_id = new_doc_rec.hindsight_doc_id
                        doc.content_hash = new_doc_rec.content_hash
                        # Cập nhật file_hash sang actual_file_hash mới tải từ MinIO để tránh lặp vô hạn
                        doc.file_hash = actual_file_hash
                        doc.is_archived = False
                        
                        # Xóa bản ghi phụ vừa tạo bởi ingestor để giữ nguyên ID gốc
                        db.delete(new_doc_rec)
                        db.commit()
                        
                    log_audit_event_sync(
                        db,
                        event_type="RECONCILIATION_HEALED",
                        severity="WARNING",
                        message=f"Self-healed content/checksum mismatch for doc {doc.document_name}",
                        details={
                            "document_id": str(doc.id),
                            "file_hash_mismatch": file_hash_mismatch,
                            "content_hash_mismatch": content_hash_mismatch,
                            "hindsight_missing": hindsight_missing
                        }
                    )
            except Exception as e:
                # Ghi nhận lỗi đối soát
                log_audit_event_sync(
                    db,
                    event_type="RECONCILIATION_ERROR",
                    severity="ERROR",
                    message=f"Reconciliation check failed for doc {doc.document_name}: {str(e)}",
                    details={"document_id": str(doc.id)}
                )
    finally:
        db.close()


@celery_app.task(name="backend.worker.tasks.reactivate_keys_task")
def reactivate_keys_task() -> None:
    """Tự động kích hoạt lại các LlamaParse API keys bị khóa nếu đã hết hạn rate limit."""
    from datetime import datetime
    from backend.database.models import LlamaParseKey
    
    db = SyncSessionLocal()
    try:
        now = datetime.utcnow()
        expired_keys = db.query(LlamaParseKey).filter(
            LlamaParseKey.status == "EXHAUSTED",
            LlamaParseKey.rate_limit_reset_at <= now
        ).all()
        
        if expired_keys:
            print(f"Celery Beat: Reactivating {len(expired_keys)} LlamaParse keys...")
            for key in expired_keys:
                key.status = "ACTIVE"
                key.rate_limit_reset_at = None
            db.commit()
    except Exception as e:
        print(f"Error reactivating LlamaParse keys: {str(e)}")
    finally:
        db.close()


@celery_app.task(name="backend.worker.tasks.ingest_vendor_document_task")
def ingest_vendor_document_task(document_id: str, vendor_name: str, document_name: str, minio_path: str) -> None:
    """Nạp tài liệu hãng bất đồng bộ: tải từ MinIO → phân tích cú pháp → lập chỉ mục Hindsight."""
    import hashlib
    from backend.database.models import VendorDocument
    from backend.services.vendor_ingestor import VendorDocumentIngestor
    from backend.services.hindsight_client import HindsightClient
    from backend.services.key_manager import LlamaParseKeyManager
    from backend.services.local_parser import parse_docx_locally, parse_with_markitdown

    db = SyncSessionLocal()
    try:
        doc_uuid = uuid.UUID(document_id) if isinstance(document_id, str) else document_id
        doc = db.query(VendorDocument).filter(VendorDocument.id == doc_uuid).first()
        if not doc:
            return

        # Cập nhật trạng thái → PROCESSING
        doc.ingestion_status = "PROCESSING"
        doc.progress_step = "Đang tải tệp tin từ kho lưu trữ..."
        db.commit()

        # Khởi tạo MinIO storage client
        storage = MinIOStorage(
            endpoint_url=f"http://{os.getenv('MINIO_ENDPOINT', '127.0.0.1:9000')}",
            access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
            secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
            secure=False
        )
        hindsight = HindsightClient()

        # Tải file từ MinIO
        if "/" not in minio_path:
            raise ValueError(f"Invalid MinIO path: {minio_path}")
        bucket, key = minio_path.split("/", 1)
        file_bytes = storage.download_file(bucket, key)

        # 1. Tính toán file_hash sớm
        file_hash = hashlib.sha256(file_bytes).hexdigest()
        doc.file_hash = file_hash
        db.commit()

        # 2. Kiểm tra trùng lặp tệp tin hoạt động khác đã COMPLETED
        duplicate = db.query(VendorDocument).filter(
            VendorDocument.file_hash == file_hash,
            VendorDocument.ingestion_status == "COMPLETED",
            VendorDocument.is_archived == False,
            VendorDocument.id != doc.id
        ).first()

        if duplicate:
            # Tái sử dụng kết quả, bỏ qua LlamaParse
            doc.hindsight_doc_id = duplicate.hindsight_doc_id
            doc.content_hash = duplicate.content_hash
            doc.ingestion_status = "COMPLETED"
            db.commit()
            return

        # Pipeline nạp tài liệu: parsing + Hindsight indexing
        ingestor = VendorDocumentIngestor(db=db, storage_client=storage, hindsight_client=hindsight)

        _, ext = os.path.splitext(document_name)
        ext = ext.lower()

        # Phân tích cú pháp (LlamaParse xoay vòng khóa → Local fallback)
        parsed_markdown = None
        key_manager = LlamaParseKeyManager(db)
        active_key = key_manager.get_active_key()
        last_error = None

        if active_key:
            doc.progress_step = "Đang phân tích cú pháp (LlamaParse)..."
            db.commit()
            try:
                parsed_markdown = ingestor._call_llamaparse_api(file_bytes, document_name, active_key)
            except Exception as e:
                last_error = e
                key_manager.report_error(active_key)
                if "429" in str(e):
                    key_manager.mark_exhausted(active_key, reset_in_seconds=3600)
                parsed_markdown = None

        if not parsed_markdown:
            doc.progress_step = "Đang phân tích cú pháp (Local Fallback)..."
            db.commit()
            # Fallback 1: Local Docx parser
            if ext == ".docx":
                try:
                    parsed_markdown = parse_docx_locally(file_bytes)
                except Exception as docx_err:
                    print(f"Warning: Local docx conversion failed: {docx_err}")
            
            # Fallback 2: Sử dụng local markitdown
            if not parsed_markdown:
                try:
                    parsed_markdown = parse_with_markitdown(file_bytes, ext)
                except Exception as md_err:
                    print(f"Warning: Local markitdown conversion failed: {md_err}")
            
            # Fallback cuối cùng: ném lỗi nếu không có dữ liệu
            if not parsed_markdown:
                if last_error:
                    raise RuntimeError(f"LlamaParse failed and local markitdown failed: {last_error}") from last_error
                else:
                    raise RuntimeError("Failed to parse document: LlamaParse keys are exhausted and local markitdown failed.")

        # Lập chỉ mục Vector trên Hindsight
        doc.progress_step = "Đang lập chỉ mục Hindsight..."
        db.commit()
        file_hash = hashlib.sha256(file_bytes).hexdigest()
        hindsight_doc_id = hindsight.upload_document(
            filename=f"{file_hash}.md",
            content=parsed_markdown,
            vendor_name=vendor_name
        )

        # Cập nhật trạng thái → COMPLETED
        doc.hindsight_doc_id = hindsight_doc_id
        doc.content_hash = hashlib.sha256(parsed_markdown.encode('utf-8')).hexdigest()
        doc.ingestion_status = "COMPLETED"
        doc.progress_step = "Hoàn thành"
        doc.ingestion_error = None
        db.commit()

    except Exception as e:
        db.rollback()
        try:
            doc_uuid = uuid.UUID(document_id) if isinstance(document_id, str) else document_id
            failed_doc = db.query(VendorDocument).filter(VendorDocument.id == doc_uuid).first()
            if failed_doc:
                failed_doc.ingestion_status = "FAILED"
                failed_doc.progress_step = "Lỗi nạp"
                failed_doc.ingestion_error = str(e)
                db.commit()
        except Exception:
            pass
        raise e
    finally:
        db.close()
