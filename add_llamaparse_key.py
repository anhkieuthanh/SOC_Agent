import sys
import os

# Tìm đường dẫn .env ở thư mục gốc và nạp cấu hình
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(ROOT_DIR)

from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT_DIR, '.env'))

from backend.database.config import SyncSessionLocal
from backend.database.models import LlamaParseKey

def main():
    if len(sys.argv) < 2:
        print("Sử dụng: python add_llamaparse_key.py <YOUR_LLAMAPARSE_API_KEY>")
        sys.exit(1)
        
    api_key = sys.argv[1].strip()
    if not api_key:
        print("Lỗi: API Key không được để trống.")
        sys.exit(1)
        
    db = SyncSessionLocal()
    try:
        # Kiểm tra trùng lặp
        existing = db.query(LlamaParseKey).filter(LlamaParseKey.api_key == api_key).first()
        if existing:
            print(f"API Key này đã tồn tại trong cơ sở dữ liệu (Trạng thái: {existing.status}).")
            return
            
        # Thêm mới
        new_key = LlamaParseKey(api_key=api_key, status="ACTIVE", error_count=0)
        db.add(new_key)
        db.commit()
        print(f"Thêm thành công LlamaParse API Key mới: {api_key[:10]}...")
    except Exception as e:
        db.rollback()
        print(f"Lỗi khi thêm API Key: {str(e)}")
    finally:
        db.close()

if __name__ == "__main__":
    main()
