import pytest
import io
from docx import Document
from openpyxl import Workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from backend.database.config import Base
from backend.database.models import Project, ProjectRequirement
from backend.worker.tasks import process_rfp_task
from unittest.mock import MagicMock, patch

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
def test_process_rfp_table_coordinates_word(mock_storage_class, db_session: Session):
    """Kiểm tra phân tách bảng biểu Word (.docx) lưu đúng tọa độ"""
    mock_storage = MagicMock()
    mock_storage_class.return_value = mock_storage

    doc = Document()
    # Tạo bảng có 2 hàng và 3 cột
    table = doc.add_table(rows=2, cols=3)
    # Hàng tiêu đề
    table.cell(0, 0).text = "Yêu cầu kỹ thuật"
    table.cell(0, 1).text = "Khả năng đáp ứng"
    table.cell(0, 2).text = "Giải trình chi tiết"
    # Hàng dữ liệu
    table.cell(1, 0).text = "Hệ thống phải có khả năng dự phòng nguồn nóng."
    table.cell(1, 1).text = ""
    table.cell(1, 2).text = ""

    file_stream = io.BytesIO()
    doc.save(file_stream)
    mock_storage.download_file.return_value = file_stream.getvalue()

    project = Project(
        name="Word Table Project",
        customer_name="Customer X",
        rfp_file_minio_path="rfp-requests/word_table.docx",
        status="PROCESSING"
    )
    db_session.add(project)
    db_session.commit()
    
    project_id = project.id

    with patch("backend.worker.tasks.SyncSessionLocal", return_value=db_session):
        process_rfp_task(str(project_id))

    # Đọc lại yêu cầu từ DB dùng biến cục bộ project_id
    req = db_session.query(ProjectRequirement).filter(ProjectRequirement.project_id == project_id).first()
    assert req is not None
    assert req.requirement_text == "Hệ thống phải có khả năng dự phòng nguồn nóng."
    
    # Kiểm tra metadata tọa độ được ghi nhận
    meta = req.coordinate_metadata
    assert meta["type"] == "table"
    assert meta["table_index"] == 0
    assert meta["row_index"] == 1
    assert meta["req_col"] == 0
    assert meta["status_col"] == 1
    assert meta["resp_col"] == 2

@patch("backend.worker.tasks.MinIOStorage")
def test_process_rfp_coordinates_excel(mock_storage_class, db_session: Session):
    """Kiểm tra phân tách bảng tính Excel (.xlsx) lưu đúng tọa độ"""
    mock_storage = MagicMock()
    mock_storage_class.return_value = mock_storage

    wb = Workbook()
    ws = wb.active
    ws.title = "RFP_Sheet"
    # Hàng tiêu đề
    ws.append(["STT", "Yêu cầu thầu", "Độ đáp ứng", "Giải thích"])
    # Hàng dữ liệu
    ws.append([1, "Hệ thống hỗ trợ giao diện tiếng Việt.", "", ""])

    file_stream = io.BytesIO()
    wb.save(file_stream)
    mock_storage.download_file.return_value = file_stream.getvalue()

    project = Project(
        name="Excel Project",
        customer_name="Customer Y",
        rfp_file_minio_path="rfp-requests/excel_sheet.xlsx",
        status="PROCESSING"
    )
    db_session.add(project)
    db_session.commit()
    
    project_id = project.id

    with patch("backend.worker.tasks.SyncSessionLocal", return_value=db_session):
        process_rfp_task(str(project_id))

    req = db_session.query(ProjectRequirement).filter(ProjectRequirement.project_id == project_id).first()
    assert req is not None
    assert req.requirement_text == "Hệ thống hỗ trợ giao diện tiếng Việt."
    assert req.sheet_name == "RFP_Sheet"

    # Kiểm tra metadata tọa độ được ghi nhận
    meta = req.coordinate_metadata
    assert meta["type"] == "excel"
    assert meta["sheet_name"] == "RFP_Sheet"
    assert meta["row_index"] == 2
    assert meta["req_col"] == 2 # Cột B là 2
    assert meta["status_col"] == 3 # Cột C là 3
    assert meta["resp_col"] == 4 # Cột D là 4
