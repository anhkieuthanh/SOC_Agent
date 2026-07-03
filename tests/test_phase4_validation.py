import pytest
import io
from docx import Document
from openpyxl import Workbook
from backend.services.validation import validate_rfp_file, ValidationError

def test_validate_rfp_unsupported_extension():
    """Kiểm tra phần mở rộng tệp tin không hợp lệ bị từ chối chính xác"""
    with pytest.raises(ValidationError) as exc:
        validate_rfp_file("document.pdf", b"pdf content")
    assert "Unsupported file extension" in str(exc.value)

def test_validate_rfp_corrupted_docx():
    """Kiểm tra tệp tin Word (.docx) bị hỏng nhị phân bị từ chối chính xác"""
    with pytest.raises(ValidationError) as exc:
        validate_rfp_file("document.docx", b"corrupted file binary data")
    assert "Corrupted or invalid Word document structure" in str(exc.value)

def test_validate_rfp_corrupted_excel():
    """Kiểm tra tệp tin Excel (.xlsx) bị hỏng nhị phân bị từ chối chính xác"""
    with pytest.raises(ValidationError) as exc:
        validate_rfp_file("document.xlsx", b"corrupted spreadsheet data")
    assert "Corrupted or invalid Excel spreadsheet structure" in str(exc.value)

def test_validate_rfp_valid_docx():
    """Kiểm tra tệp tin Word (.docx) hợp lệ vượt qua kiểm duyệt"""
    doc = Document()
    doc.add_paragraph("RFP Requirement 1")
    file_stream = io.BytesIO()
    doc.save(file_stream)
    file_bytes = file_stream.getvalue()

    result = validate_rfp_file("document.docx", file_bytes)
    assert result is True

def test_validate_rfp_valid_excel():
    """Kiểm tra tệp tin Excel (.xlsx) hợp lệ vượt qua kiểm duyệt"""
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "RFP ID"
    ws["B1"] = "Requirement Text"
    file_stream = io.BytesIO()
    wb.save(file_stream)
    file_bytes = file_stream.getvalue()

    result = validate_rfp_file("document.xlsx", file_bytes)
    assert result is True
