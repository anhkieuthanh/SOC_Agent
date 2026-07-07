import pytest
import io
from docx import Document
from openpyxl import Workbook, load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from backend.database.config import Base
from backend.database.models import Project, ProjectRequirement
from backend.services.overwriter import InPlaceOverwriter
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

@patch("backend.services.overwriter.MinIOStorage")
def test_inplace_overwrite_word_table(mock_storage_class, db_session: Session):
    """Test ghi đè in-place bảng biểu Word (.docx)"""
    mock_storage = MagicMock()
    mock_storage_class.return_value = mock_storage

    # 1. Tạo tệp Word gốc mô phỏng
    doc = Document()
    table = doc.add_table(rows=2, cols=3)
    table.cell(0, 0).text = "Yêu cầu"
    table.cell(0, 1).text = "Compliance"
    table.cell(0, 2).text = "Giải trình"
    table.cell(1, 0).text = "Yêu cầu 1: Hỗ trợ 10Gbps"
    table.cell(1, 1).text = ""
    table.cell(1, 2).text = ""
    
    file_stream = io.BytesIO()
    doc.save(file_stream)
    mock_storage.download_file.return_value = file_stream.getvalue()

    # 2. Tạo bản ghi dự án & yêu cầu đã đáp ứng trong DB
    project = Project(
        name="Test Word Overwrite",
        customer_name="Customer Word",
        rfp_file_minio_path="rfp-requests/original_word.docx",
        status="PROCESSING"
    )
    db_session.add(project)
    db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Yêu cầu 1: Hỗ trợ 10Gbps",
        row_index=1,
        compliance_status="YES",
        bid_spec="Thiết bị đáp ứng đầy đủ.",
        reference_text="Ref doc",
        response_text="Phản hồi thầu",
        coordinate_metadata={
            "type": "table",
            "table_index": 0,
            "row_index": 1,
            "req_col": 0,
            "status_col": 1,
            "resp_col": 2
        }
    )
    db_session.add(req)
    db_session.commit()

    # 3. Thực thi ghi đè
    overwriter = InPlaceOverwriter(db=db_session, storage_client=mock_storage)
    overwriter.overwrite_project_file(str(project.id))

    # 4. Kiểm chứng DB được cập nhật minio path kết quả
    db_session.refresh(project)
    expected_path = f"rfp-results/projects/{str(project.id)}/result/Test Word Overwrite_response.docx"
    assert project.result_file_minio_path == expected_path

    # Kiểm chứng mock upload nhận tệp Word đã điền đáp án
    mock_storage.upload_file.assert_called_once()
    call_args = mock_storage.upload_file.call_args[0]
    assert call_args[0] == "rfp-results"
    assert call_args[1] == f"projects/{str(project.id)}/result/Test Word Overwrite_response.docx"
    
    # Đọc tệp tin Word đã ghi đè xem các ô được điền chính xác
    overwritten_bytes = call_args[2]
    overwritten_doc = Document(io.BytesIO(overwritten_bytes))
    overwritten_table = overwritten_doc.tables[0]
    assert overwritten_table.rows[1].cells[1].text == "Đáp ứng"
    assert overwritten_table.rows[1].cells[2].text == "Thiết bị đáp ứng đầy đủ."
    assert overwritten_table.rows[1].cells[3].text == "Ref doc"

@patch("backend.services.overwriter.MinIOStorage")
def test_inplace_overwrite_excel_sheet(mock_storage_class, db_session: Session):
    """Test ghi đè in-place bảng tính Excel (.xlsx)"""
    mock_storage = MagicMock()
    mock_storage_class.return_value = mock_storage

    # 1. Tạo tệp Excel gốc mô phỏng
    wb = Workbook()
    ws = wb.active
    ws.title = "RFP_Requirements"
    ws.append(["Yêu cầu", "Độ đáp ứng", "Chi tiết phản hồi"])
    ws.append(["Yêu cầu 2: PoE 30W", "", ""])
    
    file_stream = io.BytesIO()
    wb.save(file_stream)
    mock_storage.download_file.return_value = file_stream.getvalue()

    # 2. Tạo bản ghi dự án & yêu cầu đã đáp ứng trong DB
    project = Project(
        name="Test Excel Overwrite",
        customer_name="Customer Excel",
        rfp_file_minio_path="rfp-requests/original_excel.xlsx",
        status="PROCESSING"
    )
    db_session.add(project)
    db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Yêu cầu 2: PoE 30W",
        row_index=2,
        sheet_name="RFP_Requirements",
        compliance_status="YES",
        bid_spec="Thiết bị đáp ứng đầy đủ.",
        reference_text="Ref doc",
        response_text="Phản hồi thầu",
        coordinate_metadata={
            "type": "excel",
            "sheet_name": "RFP_Requirements",
            "row_index": 2,
            "req_col": 1,
            "status_col": 2,
            "resp_col": 3
        }
    )
    db_session.add(req)
    db_session.commit()

    # 3. Thực thi ghi đè
    overwriter = InPlaceOverwriter(db=db_session, storage_client=mock_storage)
    overwriter.overwrite_project_file(str(project.id))

    # 4. Kiểm chứng DB được cập nhật minio path kết quả
    db_session.refresh(project)
    expected_path = f"rfp-results/projects/{str(project.id)}/result/Test Excel Overwrite_response.xlsx"
    assert project.result_file_minio_path == expected_path

    # Kiểm chứng mock upload nhận tệp Excel đã điền đáp án
    mock_storage.upload_file.assert_called_once()
    call_args = mock_storage.upload_file.call_args[0]
    assert call_args[0] == "rfp-results"
    assert call_args[1] == f"projects/{str(project.id)}/result/Test Excel Overwrite_response.xlsx"
    
    # Đọc tệp tin Excel đã ghi đè xem các ô được điền chính xác
    overwritten_bytes = call_args[2]
    overwritten_wb = load_workbook(io.BytesIO(overwritten_bytes))
    overwritten_ws = overwritten_wb["RFP_Requirements"]
    assert overwritten_ws.cell(row=2, column=2).value == "Đáp ứng"
    assert overwritten_ws.cell(row=2, column=3).value == "Thiết bị đáp ứng đầy đủ."
    assert overwritten_ws.cell(row=2, column=4).value == "Ref doc"
