import os
import hashlib
import urllib.request
import json
import time
from typing import Tuple
from urllib.error import HTTPError
from sqlalchemy.orm import Session
from backend.database.models import VendorDocument
from backend.storage.minio_client import MinIOStorage
from backend.services.hindsight_client import HindsightClient
from backend.services.key_manager import LlamaParseKeyManager
from backend.services.local_parser import parse_docx_locally, parse_with_markitdown

class VendorDocumentIngestor:
    """Bộ điều phối nạp tài liệu hãng và lập chỉ mục ngữ nghĩa (Vector Indexing)."""
    
    def __init__(self, db: Session, storage_client: MinIOStorage, hindsight_client: HindsightClient):
        self.db = db
        self.storage = storage_client
        self.hindsight = hindsight_client
        self.key_manager = LlamaParseKeyManager(db)

    def ingest_document(self, vendor_name: str, document_name: str, file_data: bytes) -> str:
        """Thực thi toàn bộ chu trình nạp tài liệu hãng vào hệ thống.
        
        1. Băm SHA256 để đối soát trùng lặp sớm (Early Duplication Check).
        2. Tải tệp tin gốc nhị phân lên S3/MinIO.
        3. Phân tích cú pháp (LlamaParse xoay vòng khóa / Local fallback parser).
        4. Lập chỉ mục Vector trên Hindsight Server.
        5. Lưu trữ bản ghi vào Database.
        """
        if not file_data:
            raise ValueError("File content cannot be empty.")

        # 1. Early Duplication Check bằng SHA256
        file_hash = hashlib.sha256(file_data).hexdigest()
        existing_doc = (
            self.db.query(VendorDocument)
            .filter(
                VendorDocument.file_hash == file_hash,
                VendorDocument.is_archived == False
            )
            .first()
        )
        if existing_doc:
            return existing_doc.id

        # 2. Xác định phần mở rộng và tải tệp tin gốc lên MinIO
        _, ext = os.path.splitext(document_name)
        ext = ext.lower()
        
        # Xác định MIME Content-Type phù hợp
        if ext == ".docx":
            content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        elif ext in (".xlsx", ".xls"):
            content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        elif ext == ".pdf":
            content_type = "application/pdf"
        else:
            content_type = "application/octet-stream"

        # Tên tệp tin trên MinIO được chuẩn hóa theo format: vendor_name/file_hash.ext
        object_key = f"{vendor_name}/{file_hash}{ext}"
        self.storage.upload_file("vendor-docs", object_key, file_data, content_type)

        # 3. Phân tích cú pháp (Parsing) sang Markdown
        parsed_markdown = None
        
        # Thử sử dụng LlamaParse qua cơ chế xoay vòng khóa
        active_key = self.key_manager.get_active_key()
        last_error = None
        if active_key:
            try:
                parsed_markdown = self._call_llamaparse_api(file_data, document_name, active_key)
            except Exception as e:
                last_error = e
                # Báo cáo lỗi của khóa
                self.key_manager.report_error(active_key)
                
                # Nếu gặp lỗi Rate Limit (HTTP 429), phạt khóa tạm ngưng hoạt động trong 1 giờ
                if "429" in str(e):
                    self.key_manager.mark_exhausted(active_key, reset_in_seconds=3600)
                
                parsed_markdown = None

        # 4. Kích hoạt Local Fallback Parser nếu LlamaParse thất bại hoặc không có khóa khả dụng
        if not parsed_markdown:
            # Fallback 1: Local Docx parser
            if ext == ".docx":
                try:
                    parsed_markdown = parse_docx_locally(file_data)
                except Exception as docx_err:
                    print(f"Warning: Local docx conversion failed: {docx_err}")
            
            # Fallback 2: Sử dụng local markitdown
            if not parsed_markdown:
                try:
                    parsed_markdown = parse_with_markitdown(file_data, ext)
                except Exception as md_err:
                    print(f"Warning: Local markitdown conversion failed: {md_err}")
            
            # Fallback cuối cùng: ném lỗi nếu không có dữ liệu
            if not parsed_markdown:
                if last_error:
                    raise RuntimeError(f"LlamaParse failed and local markitdown failed: {last_error}") from last_error
                else:
                    raise RuntimeError("Failed to parse document: LlamaParse keys are exhausted and local markitdown failed.")

        # 5. Tải nội dung Markdown lên Hindsight Server
        hindsight_doc_id = self.hindsight.upload_document(
            filename=f"{file_hash}.md",
            content=parsed_markdown,
            vendor_name=vendor_name
        )

        content_hash = hashlib.sha256(parsed_markdown.encode('utf-8')).hexdigest()

        # 6. Ghi nhận cơ sở dữ liệu
        new_doc = VendorDocument(
            vendor_name=vendor_name,
            document_name=document_name,
            minio_path=f"vendor-docs/{object_key}",
            hindsight_doc_id=hindsight_doc_id,
            file_hash=file_hash,
            content_hash=content_hash,
            is_archived=False
        )
        self.db.add(new_doc)
        self.db.commit()
        self.db.refresh(new_doc)

        return new_doc.id

    def _call_llamaparse_api(self, file_data: bytes, filename: str, api_key: str) -> str:
        """Giao tiếp với LlamaParse v2 REST API (cost_effective tier) để trích xuất văn bản."""
        # Bước 1: Tải tệp lên files endpoint để lấy file_id
        upload_url = "https://api.cloud.llamaindex.ai/api/v1/beta/files"
        boundary = "----WebKitFormBoundaryLlamaParseIngest"
        
        parts = [
            f"--{boundary}".encode('utf-8'),
            b'Content-Disposition: form-data; name="purpose"',
            b"",
            b"parse",
            f"--{boundary}".encode('utf-8'),
            f'Content-Disposition: form-data; name="file"; filename="{filename}"'.encode('utf-8'),
            b"Content-Type: application/octet-stream",
            b"",
            file_data,
            f"--{boundary}--".encode('utf-8'),
            b""
        ]
        body = b"\r\n".join(parts)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}"
        }
        
        req = urllib.request.Request(
            upload_url,
            data=body,
            headers=headers,
            method="POST"
        )
        
        try:
            with urllib.request.urlopen(req) as response:
                res_data = json.loads(response.read().decode('utf-8'))
                file_id = res_data.get("id")
                if not file_id:
                    raise RuntimeError("LlamaParse upload response missing file ID.")
                
            # Bước 2: Kích hoạt job phân tích cú pháp v2 (cost_effective tier)
            parse_url = "https://api.cloud.llamaindex.ai/api/v2/parse"
            parse_payload = {
                "file_id": file_id,
                "tier": "cost_effective",
                "version": "latest"
            }
            parse_body = json.dumps(parse_payload).encode('utf-8')
            parse_headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            
            parse_req = urllib.request.Request(
                parse_url,
                data=parse_body,
                headers=parse_headers,
                method="POST"
            )
            
            with urllib.request.urlopen(parse_req) as parse_response:
                parse_data = json.loads(parse_response.read().decode('utf-8'))
                job_id = parse_data.get("id") or parse_data.get("job_id")
                if not job_id and "job" in parse_data:
                    job_id = parse_data["job"].get("id")
                    
                if not job_id:
                    raise RuntimeError("LlamaParse job creation response missing job ID.")
                
            # Bước 3: Poll kết quả v2 cho đến khi hoàn tất
            result_url = f"https://api.cloud.llamaindex.ai/api/v2/parse/{job_id}?expand=markdown"
            result_req = urllib.request.Request(
                result_url,
                headers={"Authorization": f"Bearer {api_key}"}
            )
            
            for _ in range(30):
                try:
                    with urllib.request.urlopen(result_req) as result_res:
                        if result_res.status == 200:
                            result_data = json.loads(result_res.read().decode('utf-8'))
                            status = result_data.get("job", {}).get("status")
                            if status in ("COMPLETED", "SUCCESS"):
                                markdown_data = result_data.get("markdown", {})
                                pages = markdown_data.get("pages", []) if markdown_data else []
                                return "\n\n---\n\n".join(page.get("markdown", "") for page in pages)
                            elif status in ("FAILED", "ERROR"):
                                error_msg = result_data.get("job", {}).get("error_message") or "Unknown error"
                                raise RuntimeError(f"LlamaParse job failed: {error_msg}")
                except HTTPError as e:
                    if e.code != 400:
                        raise
                time.sleep(1)
                
            raise TimeoutError("LlamaParse job compilation timed out after 30s.")
            
        except HTTPError as e:
            error_details = e.read().decode('utf-8')
            raise RuntimeError(f"LlamaParse HTTP error {e.code}: {error_details}") from e
        except Exception as e:
            raise RuntimeError(f"LlamaParse connection error: {e}") from e
