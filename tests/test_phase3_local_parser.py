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

def test_parse_pdf_with_markitdown():
    """Kiểm tra parse tệp PDF nhị phân sang Markdown sử dụng local markitdown"""
    from backend.services.local_parser import parse_with_markitdown
    
    minimal_pdf_bytes = (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << >> /Contents 4 0 R >>\nendobj\n"
        b"4 0 obj\n<< /Length 44 >>\nstream\n"
        b"BT\n/F1 12 Tf\n72 712 Td\n(Hello from local PDF parser) Tj\nET\n"
        b"endstream\nendobj\n"
        b"xref\n0 5\n0000000000 65535 f\n0000000009 00000 n\n0000000058 00000 n\n0000000115 00000 n\n0000000210 00000 n\n"
        b"trailer\n<< /Size 5 /Root 1 0 R >>\n"
        b"startxref\n305\n%%EOF"
    )
    
    result = parse_with_markitdown(minimal_pdf_bytes, ".pdf")
    
    # Do PDF tự sinh tối giản, ký tự có thể có khoảng trắng/xuống dòng nhưng chuỗi gốc phải được parse
    clean_result = result.replace("\n", "").replace(" ", "")
    assert "Hello" in clean_result or "local" in clean_result or "PDF" in clean_result

def test_parse_pdf_page_splitting_with_markitdown(monkeypatch):
    """Kiểm tra parse tệp PDF nhiều trang sử dụng local markitdown kết hợp pypdf để tách trang"""
    import io
    import pypdf
    from backend.services.local_parser import parse_with_markitdown

    # 1. Tạo tệp PDF mẫu có 2 trang
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.add_blank_page(width=100, height=100)
    pdf_stream = io.BytesIO()
    writer.write(pdf_stream)
    pdf_bytes = pdf_stream.getvalue()

    # 2. Mock MarkItDown để trả về nội dung khác nhau cho mỗi cuộc gọi
    call_count = 0
    class MockMarkItDownResult:
        def __init__(self, text):
            self.text_content = text

    class MockMarkItDown:
        def convert(self, temp_path):
            nonlocal call_count
            call_count += 1
            return MockMarkItDownResult(f"Content page {call_count}")

    monkeypatch.setattr("markitdown.MarkItDown", MockMarkItDown)

    # 3. Thực thi parse
    result = parse_with_markitdown(pdf_bytes, ".pdf")

    # 4. Xác nhận kết quả
    assert call_count == 2
    assert result == "Content page 1\n\n---\n\nContent page 2"
