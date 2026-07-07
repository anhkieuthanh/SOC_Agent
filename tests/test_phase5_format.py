import pytest
import io
from docx import Document
from docx.shared import Pt, RGBColor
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
def test_excel_merged_cell_overwrite(mock_storage_class, db_session: Session):
    """Test ghi đè in-place vào ô gộp (merged cells) trong Excel."""
    mock_storage = MagicMock()
    mock_storage_class.return_value = mock_storage

    # 1. Tạo tệp Excel mô phỏng chứa ô gộp
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    
    # Gộp ô dọc trong từng cột: cột B (B2:B3) và cột C (C2:C3)
    ws.merge_cells('B2:B3')
    ws.merge_cells('C2:C3')
    
    # Đặt giá trị ban đầu vào ô gốc của mỗi cột
    ws['B2'] = "Original Status"
    ws['C2'] = "Original Response"
    
    file_stream = io.BytesIO()
    wb.save(file_stream)
    mock_storage.download_file.return_value = file_stream.getvalue()

    # 2. Tạo bản ghi dự án & yêu cầu thầu chỉ định tọa độ ở B3 (row 3, col 2) và C3 (row 3, col 3)
    project = Project(
        name="Test Excel Merged Cell",
        customer_name="Customer Excel",
        rfp_file_minio_path="rfp-requests/original_excel.xlsx",
        status="PROCESSING"
    )
    db_session.add(project)
    db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Yêu cầu thầu Excel",
        row_index=1,
        compliance_status="YES",
        bid_spec="Giải trình chi tiết",
        response_text="Giải trình chi tiết",
        coordinate_metadata={
            "type": "excel",
            "sheet_name": "Sheet1",
            "row_index": 3,      # Nằm trong hàng 3 (bản ghi phụ)
            "status_col": 2,     # Cột B (2) -> thuộc vùng gộp B2:B3
            "resp_col": 3        # Cột C (3) -> thuộc vùng gộp C2:C3
        }
    )
    db_session.add(req)
    db_session.commit()

    # 3. Chạy overwriter
    overwriter = InPlaceOverwriter(db=db_session, storage_client=mock_storage)
    overwriter.overwrite_project_file(str(project.id))

    # Lấy file kết quả upload
    assert mock_storage.upload_file.call_count == 1
    upload_args = mock_storage.upload_file.call_args[0]
    result_bytes = upload_args[2]

    # 4. Xác minh kết quả ghi đè
    result_wb = load_workbook(io.BytesIO(result_bytes))
    result_ws = result_wb["Sheet1"]

    # Giá trị phải được ghi vào ô gốc B2 (row=2, col=2) và C2 (row=2, col=3) thay vì B3/C3
    assert result_ws.cell(row=2, column=2).value == "Đáp ứng"
    assert result_ws.cell(row=2, column=3).value == "Giải trình chi tiết"

    # Ô B3 và C3 (phụ) không được có giá trị ghi đè độc lập
    assert result_ws.cell(row=3, column=2).value is None
    assert result_ws.cell(row=3, column=3).value is None

    # Vùng gộp B2:B3 và C2:C3 phải được giữ nguyên
    merged_ranges = [str(r) for r in result_ws.merged_cells.ranges]
    assert "B2:B3" in merged_ranges
    assert "C2:C3" in merged_ranges

@patch("backend.services.overwriter.MinIOStorage")
def test_word_style_preservation(mock_storage_class, db_session: Session):
    """Test ghi đè in-place Word giữ nguyên vẹn định dạng runs gốc."""
    mock_storage = MagicMock()
    mock_storage_class.return_value = mock_storage

    # 1. Tạo tệp Word chứa bảng có ô định dạng đặc biệt
    doc = Document()
    table = doc.add_table(rows=2, cols=3)
    
    # Cấu hình ô B1 (hàng 1, cột 1 - 0-based) có font Arial, 14pt, In đậm, Màu đỏ
    cell_status = table.cell(1, 1)
    p_status = cell_status.paragraphs[0]
    run_status = p_status.add_run("Compliance Text")
    run_status.font.name = "Arial"
    run_status.font.size = Pt(14)
    run_status.bold = True
    run_status.font.color.rgb = RGBColor(255, 0, 0)

    # Cấu hình ô C1 (hàng 1, cột 2) có font Times New Roman, 12pt, In nghiêng, Màu xanh
    cell_resp = table.cell(1, 2)
    p_resp = cell_resp.paragraphs[0]
    run_resp = p_resp.add_run("Response Text")
    run_resp.font.name = "Times New Roman"
    run_resp.font.size = Pt(12)
    run_resp.italic = True
    run_resp.font.color.rgb = RGBColor(0, 0, 255)

    file_stream = io.BytesIO()
    doc.save(file_stream)
    mock_storage.download_file.return_value = file_stream.getvalue()

    # 2. Tạo bản ghi dự án & yêu cầu đã đáp ứng trong DB
    project = Project(
        name="Test Word Style",
        customer_name="Customer Word",
        rfp_file_minio_path="rfp-requests/original_word.docx",
        status="PROCESSING"
    )
    db_session.add(project)
    db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Yêu cầu thầu Word",
        row_index=1,
        compliance_status="NO",
        response_text="Phù hợp 100%",
        coordinate_metadata={
            "type": "table",
            "table_index": 0,
            "row_index": 1,
            "status_col": 1,
            "resp_col": 2
        }
    )
    db_session.add(req)
    db_session.commit()

    # 3. Chạy overwriter
    overwriter = InPlaceOverwriter(db=db_session, storage_client=mock_storage)
    overwriter.overwrite_project_file(str(project.id))

    # Lấy file kết quả upload
    assert mock_storage.upload_file.call_count == 1
    upload_args = mock_storage.upload_file.call_args[0]
    result_bytes = upload_args[2]

    # 4. Xác minh style được bảo toàn
    result_doc = Document(io.BytesIO(result_bytes))
    result_table = result_doc.tables[0]
    
    # Kiểm tra ô status (Cột 1)
    res_cell_status = result_table.rows[1].cells[1]
    assert len(res_cell_status.paragraphs) == 1
    res_run_status = res_cell_status.paragraphs[0].runs[0]
    assert res_run_status.text == "Không đáp ứng"
    assert res_run_status.font.name == "Arial"
    assert res_run_status.font.size == Pt(14)
    assert res_run_status.bold is True
    assert res_run_status.font.color.rgb == RGBColor(255, 0, 0)

    # Kiểm tra ô response gốc (Cột 4)
    res_cell_resp = result_table.rows[1].cells[4]
    assert len(res_cell_resp.paragraphs) == 1
    res_run_resp = res_cell_resp.paragraphs[0].runs[0]
    assert res_run_resp.text == "Response Text"
    assert res_run_resp.font.name == "Times New Roman"
    assert res_run_resp.font.size == Pt(12)
    assert res_run_resp.italic is True
    assert res_run_resp.font.color.rgb == RGBColor(0, 0, 255)
