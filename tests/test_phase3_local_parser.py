import io
import pytest
from docx import Document
from backend.services.local_parser import parse_docx_locally

def test_parse_docx_locally_success():
    """Kiểm tra parse tệp docx nhị phân thành công sang Markdown cấu trúc"""
    doc = Document()
    doc.add_heading("Tiêu đề lớn", level=1)
    doc.add_paragraph("Mô tả chung về sản phẩm.")
    
    # Thêm tiêu đề phụ với Style đặc thù
    h2 = doc.add_paragraph("Chi tiết kỹ thuật")
    h2.style = doc.styles["Heading 2"]
    
    doc.add_paragraph("Dòng cấu hình 1.")
    doc.add_paragraph("   ")  # Đoạn trắng cần được lọc bỏ
    doc.add_paragraph("Dòng cấu hình 2.")
    
    # Lưu vào BytesIO để giả lập tệp tin tải từ MinIO
    file_stream = io.BytesIO()
    doc.save(file_stream)
    file_bytes = file_stream.getvalue()

    # Thực thi parse
    result = parse_docx_locally(file_bytes)
    
    # Xác nhận định dạng Markdown được chuyển đổi đúng đắn
    assert "# Tiêu đề lớn" in result
    assert "Mô tả chung về sản phẩm." in result
    assert "## Chi tiết kỹ thuật" in result
    assert "Dòng cấu hình 1." in result
    assert "Dòng cấu hình 2." in result
    assert "  " not in [line.strip() for line in result.split("\n")] # Không chứa dòng trắng vô nghĩa
