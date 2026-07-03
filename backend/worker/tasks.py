import os
import io
import uuid
from docx import Document
from openpyxl import load_workbook
from backend.worker.celery_app import celery_app
from backend.database.config import SyncSessionLocal
from backend.database.models import Project, ProjectRequirement
from backend.storage.minio_client import MinIOStorage

@celery_app.task(name="backend.worker.tasks.process_rfp_task")
def process_rfp_task(project_id: str) -> None:
    """Tải tệp RFP từ MinIO, tách thành danh sách dòng yêu cầu và lưu vào database.
    
    Thực hiện tăng biến đếm processed_rows nguyên tử (Atomic Update) 
    để ngăn ngừa Race Condition khi có nhiều workers chạy song song.
    """
    db = SyncSessionLocal()
    try:
        # Ép kiểu chuỗi sang đối tượng UUID để tương thích kiểu cột DB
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

        # Phân tích path lưu trữ MinIO (vd: rfp-requests/filename.docx)
        if not project.rfp_file_minio_path or "/" not in project.rfp_file_minio_path:
            raise ValueError(f"Invalid RFP MinIO path: {project.rfp_file_minio_path}")
            
        bucket, key = project.rfp_file_minio_path.split("/", 1)
        file_bytes = storage.download_file(bucket, key)

        # 3. Phân tách dòng yêu cầu thầu (RFP Splitting)
        _, ext = os.path.splitext(project.rfp_file_minio_path)
        ext = ext.lower()

        requirements_text = []

        if ext == ".docx":
            doc = Document(io.BytesIO(file_bytes))
            for p in doc.paragraphs:
                text = p.text.strip()
                if text:
                    requirements_text.append(text)
        elif ext in (".xlsx", ".xls"):
            wb = load_workbook(io.BytesIO(file_bytes), read_only=True)
            sheet = wb.active
            for r in range(1, sheet.max_row + 1):
                # Gộp các cell của hàng bằng dấu gạch ngang phân cách
                row_cells = [sheet.cell(row=r, column=c).value for c in range(1, sheet.max_column + 1)]
                row_text = " | ".join([str(val).strip() for val in row_cells if val is not None])
                if row_text:
                    requirements_text.append(row_text)

        # Ghi nhận tổng số dòng yêu cầu thầu
        project.total_rows = len(requirements_text)
        db.commit()

        # 4. Ghi nhận từng dòng vào bảng project_requirements và cập nhật tiến độ nguyên tử
        for idx, req_text in enumerate(requirements_text, start=1):
            requirement = ProjectRequirement(
                project_id=project.id,
                requirement_text=req_text,
                row_index=idx,
                compliance_status=None,
                response_text=None
            )
            db.add(requirement)
            db.commit()

            # Atomic Update: Tăng chỉ số tiến trình ngay tại mức Database
            # tương đương câu lệnh SQL: UPDATE projects SET processed_rows = processed_rows + 1 WHERE id = :id
            db.query(Project).filter(Project.id == project.id).update(
                {Project.processed_rows: Project.processed_rows + 1}
            )
            db.commit()

        # Cập nhật trạng thái dự án hoàn tất
        project.status = "COMPLETED"
        db.commit()

    except Exception as e:
        # Trường hợp xảy ra lỗi, chuyển trạng thái dự án thành FAILED để người dùng nhận diện
        db.rollback()
        try:
            proj_uuid = uuid.UUID(project_id) if isinstance(project_id, str) else project_id
            failed_project = db.query(Project).filter(Project.id == proj_uuid).first()
            if failed_project:
                failed_project.status = "FAILED"
                db.commit()
        except Exception:
            pass
        raise e
    finally:
        db.close()
