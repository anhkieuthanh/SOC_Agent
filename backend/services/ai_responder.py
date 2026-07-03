import json
import uuid
import urllib.request
from urllib.error import HTTPError
from sqlalchemy.orm import Session
from backend.database.models import ProjectRequirement, VendorDocument, RequirementReference
from backend.services.hindsight_client import HindsightClient, get_bank_id_for_vendor

class AIResponder:
    """Dịch vụ AI tổng hợp tri thức hãng, đưa ra trạng thái đáp ứng và trích dẫn nguồn."""
    
    def __init__(self, db: Session, hindsight_client: HindsightClient):
        self.db = db
        self.hindsight = hindsight_client

    def respond_to_requirement(self, requirement_id: str, vendor_name: str) -> None:
        """Xử lý phân tích một yêu cầu thầu đối chiếu với tài liệu của hãng.
        
        1. Gọi Hindsight Recall để tìm tài liệu của hãng khớp nhất.
        2. Tự động đánh giá trạng thái đáp ứng (YES/NO/PARTIAL/NO_DATA).
        3. Ghi nhận phản hồi và tạo liên kết trích dẫn (RequirementReference) trong DB.
        """
        req_uuid = uuid.UUID(requirement_id) if isinstance(requirement_id, str) else requirement_id
        
        requirement = self.db.query(ProjectRequirement).filter(ProjectRequirement.id == req_uuid).first()
        if not requirement:
            return

        # 1. Gọi Hindsight Recall để lấy ngữ cảnh tri thức
        try:
            recall_data = self._call_hindsight_recall(requirement.requirement_text, vendor_name)
        except Exception as e:
            # Fallback nếu Hindsight Server lỗi/ngắt kết nối
            requirement.compliance_status = "FAILED"
            requirement.response_text = f"Lỗi hệ thống khi gọi Core AI: {str(e)}"
            self.db.commit()
            return

        results = recall_data.get("results", [])
        if not results:
            requirement.compliance_status = "NO_DATA"
            requirement.response_text = f"Không tìm thấy dữ liệu kỹ thuật của hãng {vendor_name} hỗ trợ yêu cầu này."
            self.db.commit()
            return

        # 2. Xử lý phân tích kết quả và gán trạng thái đáp ứng thầu
        matched_texts = []
        doc_ids = set()
        
        # Mặc định là YES trừ khi phát hiện từ khóa phủ định
        has_negative = False
        has_partial = False
        
        for item in results:
            text = item.get("text", "")
            doc_id = item.get("document_id")
            
            matched_texts.append(text)
            if doc_id:
                doc_ids.add(doc_id)
                
            text_lower = text.lower()
            if any(word in text_lower for word in ["not support", "unsupported", "cannot", "does not support", "không hỗ trợ", "không đáp ứng"]):
                has_negative = True
            elif any(word in text_lower for word in ["partial", "partially", "hỗ trợ một phần", "đáp ứng một phần"]):
                has_partial = True

        if has_negative:
            status = "NO"
        elif has_partial:
            status = "PARTIAL"
        else:
            status = "YES"

        requirement.compliance_status = status
        requirement.response_text = f"Dựa trên tài liệu chính thức của hãng {vendor_name}:\n" + "\n".join([f"- {txt}" for txt in matched_texts])
        self.db.commit()

        # 3. Tạo trích dẫn nguồn (RequirementReference) trong DB
        for doc_id in doc_ids:
            # So khớp mã tài liệu của Hindsight với bảng VendorDocument trong DB
            vendor_doc = self.db.query(VendorDocument).filter(VendorDocument.hindsight_doc_id == doc_id).first()
            if vendor_doc:
                # Kiểm tra xem đã tồn tại trích dẫn này chưa để tránh trùng lặp
                existing_ref = (
                    self.db.query(RequirementReference)
                    .filter(
                        RequirementReference.requirement_id == requirement.id,
                        RequirementReference.vendor_document_id == vendor_doc.id
                    )
                    .first()
                )
                if not existing_ref:
                    ref = RequirementReference(
                        requirement_id=requirement.id,
                        vendor_document_id=vendor_doc.id
                    )
                    self.db.add(ref)
        
        self.db.commit()

    def _call_hindsight_recall(self, query: str, vendor_name: str) -> dict:
        """Thực hiện HTTP POST request gọi API Recall của Hindsight Server."""
        bank_id = get_bank_id_for_vendor(vendor_name)
        url = f"{self.hindsight.base_url}/v1/default/banks/{bank_id}/memories/recall"
        headers = {
            "Authorization": f"Bearer {self.hindsight.api_key}",
            "Content-Type": "application/json"
        }
        
        # Cấu hình payload truy vấn tìm kiếm nâng cao
        payload = {
            "query": query,
            "prefer_observations": True,
            "include": {
                "chunks": {}  # Đảm bảo lấy được cả các text chunks gốc
            }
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
                return json.loads(response.read().decode('utf-8'))
        except HTTPError as e:
            error_msg = e.read().decode('utf-8')
            raise RuntimeError(f"Hindsight recall API failed with status {e.code}: {error_msg}") from e
        except Exception as e:
            raise RuntimeError(f"Hindsight connection error: {e}") from e
