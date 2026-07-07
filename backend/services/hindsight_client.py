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
        """Tạo một memory bank mới trong Hindsight và áp cấu hình tối ưu."""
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
                res_data = json.loads(response.read().decode('utf-8'))
        except HTTPError as e:
            error_msg = e.read().decode('utf-8')
            # Nếu bank đã tồn tại, ta vẫn tiếp tục cấu hình mẫu
            if e.code not in (400, 409):
                raise RuntimeError(f"Hindsight create bank failed with status {e.code}: {error_msg}") from e
            res_data = {"message": "Bank already exists or provisioned"}
        except Exception as e:
            raise RuntimeError(f"Hindsight connection failed during bank creation: {e}") from e

        # Áp cấu hình tối ưu phù hợp với bài toán thầu
        self.configure_bank_template(bank_id)
        return res_data

    def configure_bank_template(self, bank_id: str) -> None:
        """Áp dụng cấu hình Hindsight tối ưu hóa cho bài toán làm đáp ứng thầu."""
        config_payload = {
            "retain_extraction_mode": "concise",
            "retain_chunk_size": 3000,
            "enable_observations": True,
            "disposition_skepticism": 5,
            "disposition_literalism": 5,
            "disposition_empathy": 1
        }

        if bank_id.startswith("vendor-"):
            config_payload.update({
                "reflect_mission": (
                    "You are a precise technical data lookup assistant. You only answer using verified, "
                    "literal facts about the product specifications, models, and capacity values. Avoid making logical leaps "
                    "or assuming a feature exists if not explicitly documented."
                ),
                "retain_mission": (
                    "Always extract precise technical specifications, model numbers, standards compliance (such as IEEE, ISO, IP rating), "
                    "dimensions, capacities, ports, protocols, and performance metrics. Ignore marketing claims, promotional text, "
                    "company history, and sales contacts."
                ),
                "observations_mission": (
                    "Consolidate and synthesize duplicate specifications of the same model into single clean technical facts. "
                    "Always preserve specific hardware capacities, software protocols, and environmental parameters."
                )
            })
        elif bank_id.startswith("customer-"):
            config_payload.update({
                "reflect_mission": (
                    "You are a bidding history lookup assistant. You locate past requirements and responses that match technical queries literally."
                ),
                "retain_mission": (
                    "Always extract previous bidding requirements, technical specifications matched, compliance results (YES/NO/PARTIAL), "
                    "and explanatory responses. Ignore administrative details, buyer contact info, and generic RFP boilerplate."
                ),
                "observations_mission": (
                    "Consolidate historical bidding requirements into stable patterns of compliance justifications."
                )
            })
        else:
            config_payload.update({
                "reflect_mission": (
                    "You are a senior compliance auditor. You ground your advice in engineering experience and audit logs."
                ),
                "retain_mission": (
                    "Always extract expert engineering reviews, commentary on equipment compliance, past audit justifications, and approved workarounds."
                ),
                "observations_mission": (
                    "Consolidate recurring engineering commentary on equipment compliance."
                )
            })

        url = f"{self.base_url}/v1/default/banks/{bank_id}/config"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        data_bytes = json.dumps({"updates": config_payload}).encode('utf-8')
        req = urllib.request.Request(
            url,
            data=data_bytes,
            headers=headers,
            method="PATCH"
        )
        try:
            with urllib.request.urlopen(req) as response:
                pass
        except Exception as e:
            print(f"Warning: Failed to apply Hindsight bank config template to {bank_id}: {e}")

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
                "document_id": f"{filename}_page_{page_num}",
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
                # We always return filename as the base document ID to store in the DB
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

    def _delete_single_document_id(self, bank_id: str, doc_id: str) -> None:
        url = f"{self.base_url}/v1/default/banks/{bank_id}/documents/{doc_id}"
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
                raise RuntimeError(f"Hindsight delete failed for {doc_id} with status {e.code}: {error_msg}") from e
        except Exception as e:
            raise RuntimeError(f"Hindsight connection failed during delete for {doc_id}: {e}") from e

    def delete_document(self, document_id: str, bank_id: str = "default") -> None:
        """Xóa tài liệu và các vector lưu trữ tương ứng khỏi Hindsight."""
        # 1. Lấy danh sách các tài liệu trong bank để quét theo prefix
        try:
            docs_data = self.list_documents(bank_id)
            doc_items = docs_data.get("items", [])
        except Exception as e:
            # Fallback: nếu list thất bại, chỉ cố gắng xóa ID gốc
            print(f"Warning: Failed to list documents for prefix cleanup: {e}")
            doc_items = [{"id": document_id}]
            
        target_ids = []
        for item in doc_items:
            item_id = item.get("id") or ""
            if item_id == document_id or item_id.startswith(f"{document_id}_page_"):
                target_ids.append(item_id)
                
        if not target_ids:
            target_ids = [document_id] # Fallback
            
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=min(len(target_ids), 10)) as executor:
            futures = [
                executor.submit(self._delete_single_document_id, bank_id, t_id)
                for t_id in target_ids
            ]
            for future in as_completed(futures):
                # Ném lỗi nếu có luồng con nào bị lỗi
                future.result()

    def get_document(self, document_id: str, bank_id: str = "default") -> dict:
        """Lấy thông tin chi tiết tài liệu từ Hindsight."""
        # Thử lấy trực tiếp document_id (trong trường hợp là single page hoặc được upload thẳng)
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
            if e.code == 404:
                # Tìm tất cả tài liệu có prefix là document_id_page_
                try:
                    docs_data = self.list_documents(bank_id)
                    doc_items = docs_data.get("items", [])
                except Exception:
                    raise RuntimeError(f"Hindsight get failed with status {e.code}: {e.reason}") from e

                # Sắp xếp các page theo số trang
                page_docs = []
                for item in doc_items:
                    item_id = item.get("id") or ""
                    if item_id.startswith(f"{document_id}_page_"):
                        # Trích xuất số trang
                        try:
                            page_num = int(item_id.split("_page_")[-1])
                        except ValueError:
                            page_num = 9999
                        page_docs.append((page_num, item_id))
                
                if not page_docs:
                    raise RuntimeError(f"Hindsight get failed with status {e.code}: {e.reason}") from e
                
                page_docs.sort()
                
                # Fetch từng page và gộp lại
                import hashlib
                full_text_list = []
                total_memory_count = 0
                created_at = None
                
                for _, p_id in page_docs:
                    try:
                        p_doc = self.get_document(p_id, bank_id)
                        full_text_list.append(p_doc.get("original_text") or "")
                        total_memory_count += p_doc.get("memory_unit_count") or 0
                        if not created_at:
                            created_at = p_doc.get("created_at")
                    except Exception:
                        pass
                
                full_text = "\n\n---\n\n".join(full_text_list)
                return {
                    "id": document_id,
                    "original_text": full_text,
                    "content_hash": hashlib.sha256(full_text.encode('utf-8')).hexdigest(),
                    "memory_unit_count": total_memory_count,
                    "created_at": created_at
                }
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
