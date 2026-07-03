import pytest
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from backend.database.config import Base
from backend.database.models import Project, ProjectRequirement
from backend.worker.tasks import process_rfp_task

@pytest.fixture
def db_session() -> Session:
    """Tạo database SQLite chạy trong bộ nhớ riêng phục vụ unit test"""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    session = SessionClass()
    try:
        yield session
    finally:
        session.close()

@patch("backend.worker.tasks.MinIOStorage")
def test_process_rfp_task_execution(mock_storage_class, db_session: Session):
    """Test chu trình chạy task Celery xử lý phân tách tệp RFP"""
    # 1. Setup mock storage và mock download tệp Word
    mock_storage = MagicMock()
    mock_storage_class.return_value = mock_storage

    from docx import Document
    import io
    doc = Document()
    doc.add_paragraph("Requirement 1: System must support SSO.")
    doc.add_paragraph("Requirement 2: Data must be encrypted at rest.")
    file_stream = io.BytesIO()
    doc.save(file_stream)
    mock_storage.download_file.return_value = file_stream.getvalue()

    # 2. Khởi tạo Project trong DB
    project = Project(
        name="RFP Project X",
        customer_name="Customer Omega",
        rfp_file_minio_path="rfp-requests/test_project.docx",
        status="PROCESSING",
        total_rows=0,
        processed_rows=0
    )
    db_session.add(project)
    db_session.commit()
    
    # Lưu lại khóa chính UUID của project khi nó còn active
    project_id = project.id
    project_id_str = str(project_id)

    # 3. Thực thi task xử lý - Vá (patch) đối tượng SyncSessionLocal trực tiếp tại module tasks
    # và mock respond_to_requirement để tránh gọi Hindsight ngoài luồng
    with patch("backend.worker.tasks.SyncSessionLocal", return_value=db_session), \
         patch("backend.services.ai_responder.AIResponder.respond_to_requirement") as mock_respond:
        process_rfp_task(project_id_str)
        assert mock_respond.call_count == 2

    # 4. Kiểm chứng DB bằng cách query lại từ đầu dùng biến cục bộ project_id
    updated_project = db_session.query(Project).filter(Project.id == project_id).first()
    assert updated_project is not None
    
    # Project status phải chuyển thành REVIEWING
    assert updated_project.status == "REVIEWING"
    assert updated_project.total_rows == 2
    assert updated_project.processed_rows == 2

    # Các yêu cầu phải được lưu tách biệt
    requirements = db_session.query(ProjectRequirement).filter(ProjectRequirement.project_id == project_id).all()
    assert len(requirements) == 2
    assert requirements[0].requirement_text == "Requirement 1: System must support SSO."
    assert requirements[0].row_index == 1
    assert requirements[1].requirement_text == "Requirement 2: Data must be encrypted at rest."
    assert requirements[1].row_index == 2


@patch("backend.worker.tasks.MinIOStorage")
def test_process_rfp_task_with_column_mapping_skip(mock_storage_class, db_session: Session):
    """Test Celery task bỏ qua sheet có skip=true và dùng cột tùy biến"""
    import io
    from openpyxl import Workbook

    mock_storage = MagicMock()
    mock_storage_class.return_value = mock_storage

    # Tạo file Excel 2 sheet
    wb = Workbook()
    ws1 = wb.active
    ws1.title = "Main"
    # Cột 0: ID, Cột 1: Nội dung, Cột 2: Trạng thái, Cột 3: Ghi chú
    ws1.append(["ID", "Nội dung yêu cầu", "Trạng thái", "Ghi chú"])
    ws1.append(["1", "Req A from Main", "OK", "Note A"])
    ws1.append(["2", "Req B from Main", "NOK", "Note B"])

    ws2 = wb.create_sheet("Notes")
    ws2.append(["Ghi chú", "Ngày"])
    ws2.append(["Note 1", "2026-01-01"])

    file_stream = io.BytesIO()
    wb.save(file_stream)
    mock_storage.download_file.return_value = file_stream.getvalue()

    # Tạo project với column_mapping: skip Notes, dùng cột 1 là req cho Main
    project = Project(
        name="Column Mapping Test",
        customer_name="Customer Test",
        rfp_file_minio_path="rfp-requests/test_mapping.xlsx",
        status="PROCESSING",
        total_rows=0,
        processed_rows=0,
        column_mapping={
            "sheet_Main": {
                "req_col": 1,       # Cột "Nội dung yêu cầu" (0-based index)
                "status_col": 2,    # Cột "Trạng thái"
                "resp_col": 3,      # Cột "Ghi chú"
                "skip": False
            },
            "sheet_Notes": {
                "req_col": 0,
                "status_col": 1,
                "resp_col": -1,
                "skip": True        # BỎ QUA sheet Notes
            }
        }
    )
    db_session.add(project)
    db_session.commit()
    project_id = project.id
    project_id_str = str(project_id)

    with patch("backend.worker.tasks.SyncSessionLocal", return_value=db_session), \
         patch("backend.services.ai_responder.AIResponder.respond_to_requirement"):
        process_rfp_task(project_id_str)

    updated_project = db_session.query(Project).filter(Project.id == project_id).first()

    # Chỉ trích xuất 2 dòng từ sheet Main, sheet Notes bị skip
    assert updated_project.total_rows == 2
    assert updated_project.status == "REVIEWING"

    requirements = db_session.query(ProjectRequirement).filter(
        ProjectRequirement.project_id == project_id
    ).order_by(ProjectRequirement.row_index).all()

    assert len(requirements) == 2
    # Phải đúng là nội dung từ cột 1 (Nội dung yêu cầu), không phải cột 0 (ID)
    assert requirements[0].requirement_text == "Req A from Main"
    assert requirements[1].requirement_text == "Req B from Main"

