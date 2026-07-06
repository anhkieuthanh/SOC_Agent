import os
import urllib.request
import json
import re
from urllib.error import HTTPError
from typing import Optional

def get_bank_id_for_vendor(vendor_name: str) -> str:
    """Chuẩn hóa tên hãng thành bank_id của Hindsight (alphanumeric và dashes/underscores)."""
    slug = re.sub(r'[^a-zA-Z0-9_-]+', '-', vendor_name.lower()).strip('-')
    if not slug:
        slug = "unnamed"
    return f"vendor-{slug}"

class HindsightClient:
    """REST Client kết nối trực tiếp tới Hindsight API Server."""
    
    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None):
        self.base_url = (base_url or os.getenv("HINDSIGHT_API_URL", "http://127.0.0.1:8888")).rstrip('/')
        self.api_key = api_key or os.getenv("HINDSIGHT_API_KEY", "your_internal_api_key_xyz")

    def create_bank(self, bank_id: str) -> dict:
        """Tạo một memory bank mới trong Hindsight."""
        url = f"{self.base_url}/v1/default/banks/{bank_id}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        # Payload trống để Hindsight tự động tạo cấu hình mặc định
        payload = {}
        data_bytes = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            url,
            data=data_bytes,
            headers=headers,
            method="PUT"
        )
        try:
            with urllib.request.urlopen(req) as response:
                return json.loads(response.read().decode('utf-8'))
        except HTTPError as e:
            error_msg = e.read().decode('utf-8')
            raise RuntimeError(f"Hindsight create bank failed with status {e.code}: {error_msg}") from e
        except Exception as e:
            raise RuntimeError(f"Hindsight connection failed during bank creation: {e}") from e

    def upload_document(self, filename: str, content: str, vendor_name: str) -> str:
        """Nạp tài liệu Markdown (tự động phân tách theo trang) vào Hindsight Memory Bank tương ứng của hãng."""
        bank_id = get_bank_id_for_vendor(vendor_name)
        
        try:
            self.create_bank(bank_id)
        except Exception as e:
            print(f"Notice: Bank creation returned message (might already exist): {e}")

        import re
        page_markers = re.compile(r'\n\s*---\s*\n')
        pages = page_markers.split(content)

        url = f"{self.base_url}/v1/default/banks/{bank_id}/memories"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        items = []
        active_heading = "Tổng quan"
        for idx, page_content in enumerate(pages):
            page_num = idx + 1
            headings = re.findall(r'^(?:#+)\s+(.+)$', page_content, re.MULTILINE)
            if headings:
                active_heading = headings[-1].strip()
                
            items.append({
                "content": page_content,
                "document_id": filename,
                "timestamp": "unset",
                "metadata": {
                    "vendor_name": vendor_name,
                    "source": "vendor_document",
                    "page": str(page_num),
                    "heading": active_heading
                }
            })

        payload = {
            "items": items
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
                if "ids" in res_data and res_data["ids"]:
                    return res_data["ids"][0]
                return filename
        except HTTPError as e:
            error_msg = e.read().decode('utf-8')
            raise RuntimeError(f"Hindsight upload failed with status {e.code}: {error_msg}") from e
        except Exception as e:
            raise RuntimeError(f"Hindsight connection failed: {e}") from e

    def add_memory(self, bank_id: str, content: str, document_id: str, metadata: dict) -> str:
        """Thêm trực tiếp một mẩu tri thức (memory item) vào bank của Hindsight."""
        try:
            self.create_bank(bank_id)
        except Exception:
            pass

        url = f"{self.base_url}/v1/default/banks/{bank_id}/memories"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        payload = {
            "items": [
                {
                    "content": content,
                    "document_id": document_id,
                    "timestamp": "unset",
                    "metadata": metadata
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
                if "ids" in res_data and res_data["ids"]:
                    return res_data["ids"][0]
                return document_id
        except HTTPError as e:
            error_msg = e.read().decode('utf-8')
            raise RuntimeError(f"Hindsight add_memory failed with status {e.code}: {error_msg}") from e
        except Exception as e:
            raise RuntimeError(f"Hindsight connection failed: {e}") from e

    def delete_document(self, document_id: str, bank_id: str = "default") -> None:
        """Xóa tài liệu và các vector lưu trữ tương ứng khỏi Hindsight."""
        url = f"{self.base_url}/v1/default/banks/{bank_id}/documents/{document_id}"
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
            if e.code != 404:
                error_msg = e.read().decode('utf-8')
                raise RuntimeError(f"Hindsight delete failed with status {e.code}: {error_msg}") from e
        except Exception as e:
            raise RuntimeError(f"Hindsight connection failed during delete: {e}") from e

    def get_document(self, document_id: str, bank_id: str = "default") -> dict:
        """Lấy thông tin chi tiết tài liệu từ Hindsight."""
        url = f"{self.base_url}/v1/default/banks/{bank_id}/documents/{document_id}"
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

    def list_documents(self, bank_id: str) -> dict:
        """Lấy danh sách tài liệu từ một bank trong Hindsight."""
        url = f"{self.base_url}/v1/default/banks/{bank_id}/documents"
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
            if e.code == 404:
                return {"total": 0, "items": []}
            error_msg = e.read().decode('utf-8')
            raise RuntimeError(f"Hindsight list failed with status {e.code}: {error_msg}") from e
        except Exception as e:
            raise RuntimeError(f"Hindsight connection failed during list: {e}") from e
