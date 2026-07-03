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
