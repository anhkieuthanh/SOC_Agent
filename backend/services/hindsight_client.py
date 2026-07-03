import os
import urllib.request
import json
from urllib.error import HTTPError
from typing import Optional

class HindsightClient:
    """REST Client kết nối trực tiếp tới Hindsight API Server."""
    
    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None):
        self.base_url = (base_url or os.getenv("HINDSIGHT_API_URL", "http://127.0.0.1:8000")).rstrip('/')
        self.api_key = api_key or os.getenv("HINDSIGHT_API_KEY", "your_internal_api_key_xyz")

    def upload_document(self, filename: str, content: str, vendor_name: str) -> str:
        """Nạp tài liệu Markdown vào Hindsight Memory Bank.
        
        Sử dụng API /v1/default/banks/default/retain của Hindsight.
        """
        url = f"{self.base_url}/v1/default/banks/default/retain"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        # Cấu hình payload nạp tài liệu theo chuẩn schema MemoryItem
        payload = {
            "items": [
                {
                    "content": content,
                    "document_id": filename,
                    "timestamp": "unset",  # Tài liệu tham chiếu là phi thời gian
                    "metadata": {
                        "vendor_name": vendor_name,
                        "source": "vendor_document"
                    }
                }
            ]
        }
        
        data_bytes = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            url,
            data=data_bytes,
            headers=headers,
            method="POST"
        )
        
        try:
            with urllib.request.urlopen(req) as response:
                res_data = json.loads(response.read().decode('utf-8'))
                # Lấy ID của document đã được lưu thành công
                # Thường phản hồi trả về danh sách kết quả cho items
                if "ids" in res_data and res_data["ids"]:
                    return res_data["ids"][0]
                return filename
        except HTTPError as e:
            error_msg = e.read().decode('utf-8')
            raise RuntimeError(f"Hindsight upload failed with status {e.code}: {error_msg}") from e
        except Exception as e:
            raise RuntimeError(f"Hindsight connection failed: {e}") from e

    def delete_document(self, document_id: str) -> None:
        """Xóa tài liệu và các vector lưu trữ tương ứng khỏi Hindsight."""
        url = f"{self.base_url}/v1/default/banks/default/documents/{document_id}"
        headers = {
            "Authorization": f"Bearer {self.api_key}"
        }
        req = urllib.request.Request(
            url,
            headers=headers,
            method="DELETE"
        )
        try:
            with urllib.request.urlopen(req) as response:
                if response.status not in (200, 204):
                    raise RuntimeError(f"Unexpected status: {response.status}")
        except HTTPError as e:
            # Cho phép bỏ qua lỗi nếu document không còn tồn tại trên server Hindsight (idempotent)
            if e.code != 404:
                error_msg = e.read().decode('utf-8')
                raise RuntimeError(f"Hindsight delete failed with status {e.code}: {error_msg}") from e
        except Exception as e:
            raise RuntimeError(f"Hindsight connection failed during delete: {e}") from e

    def get_document(self, document_id: str) -> dict:
        """Lấy thông tin chi tiết tài liệu từ Hindsight."""
        url = f"{self.base_url}/v1/default/banks/default/documents/{document_id}"
        headers = {
            "Authorization": f"Bearer {self.api_key}"
        }
        req = urllib.request.Request(
            url,
            headers=headers,
            method="GET"
        )
        try:
            with urllib.request.urlopen(req) as response:
                return json.loads(response.read().decode('utf-8'))
        except HTTPError as e:
            raise RuntimeError(f"Hindsight get failed with status {e.code}: {e.reason}") from e
        except Exception as e:
            raise RuntimeError(f"Hindsight connection failed during get: {e}") from e


