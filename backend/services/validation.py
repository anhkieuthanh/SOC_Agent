import os
import io
from docx import Document
from openpyxl import load_workbook

class ValidationError(Exception):
    """Ngoại lệ ném ra khi tệp tin RFP không đạt tiêu chuẩn kiểm duyệt đầu vào."""
    pass

def validate_rfp_file(filename: str, file_bytes: bytes) -> bool:
    """Kiểm tra phần mở rộng và kiểm thử tính toàn vẹn nhị phân của tệp RFP.
    
    Hỗ trợ kiểm tra các định dạng .docx, .xlsx, .xls.
    Ném lỗi ValidationError nếu tệp không hợp lệ hoặc bị hỏng cấu trúc.
    """
    if not filename:
        raise ValidationError("Filename is empty or invalid.")
        
    _, ext = os.path.splitext(filename)
    ext = ext.lower()
    
    # 1. Kiểm tra phần mở rộng tệp tin hỗ trợ
    if ext not in ('.docx', '.xlsx', '.xls'):
        raise ValidationError(
            f"Unsupported file extension: {ext}. Only Word (.docx) and Excel (.xlsx, .xls) files are supported."
        )

    # 2. Kiểm thử cấu trúc nhị phân thực tế để đảm bảo tệp không bị hỏng (corrupted)
    if ext == '.docx':
        try:
            Document(io.BytesIO(file_bytes))
        except Exception as e:
            raise ValidationError(
                f"Corrupted or invalid Word document structure: {str(e)}"
            ) from e
            
    elif ext in ('.xlsx', '.xls'):
        try:
            # Nạp ở chế độ read_only để tối ưu hóa thời gian và tài nguyên kiểm tra cấu trúc
            load_workbook(io.BytesIO(file_bytes), read_only=True)
        except Exception as e:
            raise ValidationError(
                f"Corrupted or invalid Excel spreadsheet structure: {str(e)}"
            ) from e
            
    return True
