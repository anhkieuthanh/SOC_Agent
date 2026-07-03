import io
import pytest
from unittest.mock import patch, MagicMock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook
from docx import Document


@patch("backend.api.projects.MinIOStorage")
def test_preview_excel_single_sheet(mock_storage_class):
    """Kiểm tra API preview trả về đúng cấu trúc cho file Excel 1 sheet"""
    mock_st = MagicMock()
    mock_storage_class.return_value = mock_st

    # Tạo file Excel giả lập
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(["Yêu cầu kỹ thuật", "Khả năng đáp ứng", "Giải trình chi tiết"])
    ws.append(["Hệ thống chạy 24/7", "Đồng ý", "Giải trình A"])
    ws.append(["Hỗ trợ 1000 users", "Không", "Giải trình B"])

    file_stream = io.BytesIO()
    wb.save(file_stream)
    file_bytes = file_stream.getvalue()

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    response = client.post(
        "/api/projects/preview",
        files={"file": ("test.xlsx", file_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    )
    assert response.status_code == 200
    data = response.json()

    assert "temp_file_path" in data
    assert data["temp_file_path"].startswith("rfp-requests/temp/")
    assert len(data["items"]) == 1

    item = data["items"][0]
    assert item["id"] == "sheet_Sheet1"
    assert item["type"] == "excel"
    assert item["name"] == "Sheet1"
    assert item["headers"] == ["Yêu cầu kỹ thuật", "Khả năng đáp ứng", "Giải trình chi tiết"]
    assert len(item["preview_rows"]) == 2
    assert item["candidate_mapping"]["req_col"] == 0
    assert item["candidate_mapping"]["status_col"] == 1
    assert item["candidate_mapping"]["resp_col"] == 2
    assert item["skip"] is False

    # Kiểm tra đã upload file tạm lên MinIO
    mock_st.upload_file.assert_called_once()


@patch("backend.api.projects.MinIOStorage")
def test_preview_excel_multi_sheet_with_skip(mock_storage_class):
    """Kiểm tra API preview trả về đúng cấu trúc cho file Excel nhiều sheet"""
    mock_st = MagicMock()
    mock_storage_class.return_value = mock_st

    wb = Workbook()
    ws1 = wb.active
    ws1.title = "Requirements"
    ws1.append(["Requirement", "Status", "Response"])
    ws1.append(["Req 1", "Yes", "Resp 1"])

    ws2 = wb.create_sheet("Notes")
    ws2.append(["Ghi chú", "Ngày"])
    ws2.append(["Note 1", "2026-01-01"])

    file_stream = io.BytesIO()
    wb.save(file_stream)
    file_bytes = file_stream.getvalue()

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    response = client.post(
        "/api/projects/preview",
        files={"file": ("multi.xlsx", file_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["items"]) == 2
    assert data["items"][0]["id"] == "sheet_Requirements"
    assert data["items"][1]["id"] == "sheet_Notes"
    # Tất cả đều mặc định skip = false
    assert all(item["skip"] is False for item in data["items"])


@patch("backend.api.projects.MinIOStorage")
def test_preview_word_tables(mock_storage_class):
    """Kiểm tra API preview trả về đúng cấu trúc cho file Word có bảng"""
    mock_st = MagicMock()
    mock_storage_class.return_value = mock_st

    doc = Document()
    table = doc.add_table(rows=3, cols=3)
    table.cell(0, 0).text = "Yêu cầu"
    table.cell(0, 1).text = "Đáp ứng"
    table.cell(0, 2).text = "Giải trình"
    table.cell(1, 0).text = "Req A"
    table.cell(1, 1).text = "Có"
    table.cell(1, 2).text = "Detail A"
    table.cell(2, 0).text = "Req B"
    table.cell(2, 1).text = "Không"
    table.cell(2, 2).text = "Detail B"

    file_stream = io.BytesIO()
    doc.save(file_stream)
    file_bytes = file_stream.getvalue()

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    response = client.post(
        "/api/projects/preview",
        files={"file": ("test.docx", file_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data["items"]) == 1

    item = data["items"][0]
    assert item["id"] == "table_0"
    assert item["type"] == "table"
    assert item["name"] == "Bảng 1"
    assert item["headers"] == ["Yêu cầu", "Đáp ứng", "Giải trình"]
    assert len(item["preview_rows"]) == 2
    assert item["candidate_mapping"]["req_col"] == 0
    assert item["skip"] is False


@patch("backend.api.projects.MinIOStorage")
def test_preview_cleanup_old_temp_file(mock_storage_class):
    """Kiểm tra API preview xóa tệp tạm cũ khi người dùng thay đổi file"""
    mock_st = MagicMock()
    mock_storage_class.return_value = mock_st

    wb = Workbook()
    ws = wb.active
    ws.append(["Col A", "Col B"])
    ws.append(["Val 1", "Val 2"])

    file_stream = io.BytesIO()
    wb.save(file_stream)
    file_bytes = file_stream.getvalue()

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    response = client.post(
        "/api/projects/preview?old_temp_file_path=rfp-requests/temp/old-uuid.xlsx",
        files={"file": ("test.xlsx", file_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    )
    assert response.status_code == 200

    # Xác nhận đã gọi delete_file cho tệp tạm cũ
    mock_st.delete_file.assert_called_once_with("rfp-requests", "temp/old-uuid.xlsx")
