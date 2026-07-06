import io
from docx import Document

def parse_docx_locally(file_bytes: bytes) -> str:
    """Trích xuất nội dung văn bản và bảng biểu từ tệp Word (.docx) nhị phân sang Markdown.
    
    Hỗ trợ:
    - Định dạng tiêu đề lớn nhỏ (# Heading) dựa trên Style trong Word.
    - Lọc bỏ các đoạn văn rỗng hoặc chỉ chứa khoảng trắng.
    - Định dạng bảng biểu (Tables) sang Markdown Table tương thích chuẩn xác.
    """
    if not file_bytes:
        return ""

    doc = Document(io.BytesIO(file_bytes))
    markdown_lines = []

    # 1. Trích xuất tất cả các đoạn văn bản (Paragraphs)
    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
            
        style_name = paragraph.style.name.lower() if paragraph.style else ""
        if "heading 1" in style_name:
            markdown_lines.append(f"# {text}")
        elif "heading 2" in style_name:
            markdown_lines.append(f"## {text}")
        elif "heading 3" in style_name:
            markdown_lines.append(f"### {text}")
        else:
            markdown_lines.append(text)

    # 2. Trích xuất tất cả các bảng biểu (Tables)
    if doc.tables:
        for table in doc.tables:
            # Lưu vết số lượng cột của bảng
            col_count = 0
            for i, row in enumerate(table.rows):
                # Thay thế ký tự xuống dòng bên trong cell bằng khoảng trắng để tránh vỡ markdown table
                cells_text = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if not any(cells_text):
                    continue
                
                # Cập nhật số lượng cột thực tế
                if i == 0:
                    col_count = len(cells_text)
                
                # Thêm dòng dữ liệu bảng
                markdown_lines.append("| " + " | ".join(cells_text) + " |")
                
                # Tạo đường kẻ ngang phân tách header cho dòng đầu tiên
                if i == 0 and col_count > 0:
                    separators = ["---"] * col_count
                    markdown_lines.append("| " + " | ".join(separators) + " |")
            # Thêm dòng trống ngăn cách các bảng
            markdown_lines.append("")

    return "\n\n".join(markdown_lines)

def parse_with_markitdown(file_bytes: bytes, file_ext: str) -> str:
    """Sử dụng thư viện markitdown để parse tài liệu sang Markdown (hỗ trợ PDF, DOCX, XLSX, v.v.)."""
    import tempfile
    import os
    from markitdown import MarkItDown

    if not file_bytes:
        return ""
    
    suffix = file_ext if file_ext.startswith(".") else f".{file_ext}"
    
    if suffix.lower() == ".pdf":
        import pypdf
        try:
            reader = pypdf.PdfReader(io.BytesIO(file_bytes))
            pages_content = []
            md = MarkItDown()
            
            for page in reader.pages:
                writer = pypdf.PdfWriter()
                writer.add_page(page)
                page_io = io.BytesIO()
                writer.write(page_io)
                page_bytes = page_io.getvalue()
                
                with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
                    f.write(page_bytes)
                    temp_path = f.name
                
                try:
                    result = md.convert(temp_path)
                    pages_content.append(result.text_content or "")
                finally:
                    if os.path.exists(temp_path):
                        os.remove(temp_path)
            
            return "\n\n---\n\n".join(pages_content)
        except Exception as e:
            # Fallback to single file parsing if splitting fails
            print(f"Warning: PDF page splitting failed, falling back to full file parsing: {e}")

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
        f.write(file_bytes)
        temp_path = f.name
        
    try:
        md = MarkItDown()
        result = md.convert(temp_path)
        return result.text_content or ""
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
