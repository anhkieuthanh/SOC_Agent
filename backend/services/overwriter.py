import os
import io
import uuid
import re
from docx import Document
from docx.shared import RGBColor
from openpyxl import load_workbook
from openpyxl.styles import Font
from sqlalchemy.orm import Session
from backend.database.models import Project, ProjectRequirement
from backend.storage.minio_client import MinIOStorage

class InPlaceOverwriter:
    """Dịch vụ ghi đè in-place câu trả lời thầu vào tệp tin gốc để bảo toàn định dạng."""
    
    def __init__(self, db: Session, storage_client: MinIOStorage):
        self.db = db
        self.storage = storage_client

    def overwrite_project_file(self, project_id: str) -> None:
        """Tải tệp RFP gốc, ghi đè câu trả lời theo tọa độ lưu trữ, và tải kết quả lên MinIO."""
        proj_uuid = uuid.UUID(project_id) if isinstance(project_id, str) else project_id
        
        project = self.db.query(Project).filter(Project.id == proj_uuid).first()
        if not project or not project.rfp_file_minio_path:
            return

        # 1. Tải tệp RFP gốc từ MinIO
        parts = project.rfp_file_minio_path.split("/", 1)
        bucket = parts[0]
        key = parts[1]
        file_bytes = self.storage.download_file(bucket, key)

        _, ext = os.path.splitext(project.rfp_file_minio_path)
        ext = ext.lower()

        # Lấy danh sách các yêu cầu thầu đã được trả lời
        requirements = (
            self.db.query(ProjectRequirement)
            .filter(
                ProjectRequirement.project_id == project.id,
                ProjectRequirement.compliance_status.isnot(None)
            )
            .all()
        )
        if not requirements:
            return

        result_stream = io.BytesIO()

        # 2. Xử lý ghi đè in-place tùy theo định dạng tệp tin
        if ext == ".docx":
            doc = Document(io.BytesIO(file_bytes))
            for req in requirements:
                meta = req.coordinate_metadata
                if not meta:
                    continue
                
                meta_type = meta.get("type")
                
                # Trường hợp yêu cầu thầu nằm trong bảng biểu
                if meta_type == "table":
                    t_idx = meta.get("table_index")
                    r_idx = meta.get("row_index")
                    status_col = meta.get("status_col")
                    resp_col = meta.get("resp_col")
                    
                    if t_idx is not None and t_idx < len(doc.tables):
                        table = doc.tables[t_idx]
                        if r_idx is not None and r_idx < len(table.rows):
                            row = table.rows[r_idx]
                            
                            # Hàm phụ ghi đè giữ style cho cell Word
                            def write_word_cell_preserving_style(cell, text, is_red=False):
                                if not cell.paragraphs:
                                    cell.text = text
                                    return
                                p = cell.paragraphs[0]
                                if p.runs:
                                    # Ghi đè vào run đầu tiên để kế thừa style cũ
                                    p.runs[0].text = text
                                    if is_red:
                                        p.runs[0].font.color.rgb = RGBColor(255, 0, 0)
                                    else:
                                        p.runs[0].font.color.rgb = None
                                    # Xóa các runs khác ngoài run đầu tiên
                                    for r in list(p.runs[1:]):
                                        r._element.getparent().remove(r._element)
                                else:
                                    run = p.add_run(text)
                                    if is_red:
                                        run.font.color.rgb = RGBColor(255, 0, 0)
                                    
                                # Xóa các paragraphs thừa
                                for extra_p in list(cell.paragraphs[1:]):
                                    p_element = extra_p._p
                                    p_element.getparent().remove(p_element)

                            status_map = {
                                "YES": "Đáp ứng",
                                "NO": "Không đáp ứng",
                                "PARTIAL": "Đáp ứng 1 phần"
                            }
                            viet_status = status_map.get(req.compliance_status, req.compliance_status)
                            is_red = req.compliance_status in ("NO", "PARTIAL")

                            # Ghi đè trạng thái đáp ứng
                            if status_col is not None and 0 <= status_col < len(row.cells):
                                write_word_cell_preserving_style(row.cells[status_col], viet_status, is_red=is_red)
                            # Ghi đè nội dung giải trình chi tiết
                            if resp_col is not None and 0 <= resp_col < len(row.cells):
                                write_word_cell_preserving_style(row.cells[resp_col], req.response_text or "")
                                
                # Trường hợp yêu cầu thầu là đoạn văn bản tự do
                elif meta_type == "paragraph":
                    p_idx = meta.get("paragraph_index")
                    if p_idx is not None and p_idx < len(doc.paragraphs):
                        p = doc.paragraphs[p_idx]
                        # Ghi bổ sung đáp án xuống ngay sau đoạn văn gốc
                        p.text = p.text + f"\n[{req.compliance_status}] {req.response_text or ''}"

            doc.save(result_stream)

        elif ext in (".xlsx", ".xls"):
            # Load workbook ở chế độ ghi (không đặt read_only=True)
            wb = load_workbook(io.BytesIO(file_bytes))
            for req in requirements:
                meta = req.coordinate_metadata
                if not meta:
                    continue
                
                meta_type = meta.get("type")
                if meta_type == "excel":
                    s_name = meta.get("sheet_name")
                    r_idx = meta.get("row_index")
                    status_col = meta.get("status_col")
                    resp_col = meta.get("resp_col")
                    
                    if s_name in wb.sheetnames:
                        ws = wb[s_name]
                        
                        # Hàm phụ để tìm ô gốc Top-Left của một dải ô gộp
                        def get_target_cell(row_idx, col_idx):
                            for merged_range in ws.merged_cells.ranges:
                                if merged_range.min_row <= row_idx <= merged_range.max_row and merged_range.min_col <= col_idx <= merged_range.max_col:
                                    return ws.cell(row=merged_range.min_row, column=merged_range.min_col)
                            return ws.cell(row=row_idx, column=col_idx)

                        status_map = {
                            "YES": "Đáp ứng",
                            "NO": "Không đáp ứng",
                            "PARTIAL": "Đáp ứng 1 phần"
                        }
                        viet_status = status_map.get(req.compliance_status, req.compliance_status)
                        is_red = req.compliance_status in ("NO", "PARTIAL")

                        # Ghi đè trạng thái đáp ứng (openpyxl cell access là 1-based)
                        if status_col is not None and status_col > 0:
                            cell = get_target_cell(r_idx, status_col)
                            cell.value = viet_status
                            if is_red:
                                orig_font = cell.font
                                if orig_font:
                                    cell.font = Font(
                                        name=orig_font.name,
                                        size=orig_font.size,
                                        bold=orig_font.bold,
                                        italic=orig_font.italic,
                                        charset=orig_font.charset,
                                        color="FF0000",
                                        underline=orig_font.underline,
                                        strike=orig_font.strike,
                                        vertAlign=orig_font.vertAlign,
                                        scheme=orig_font.scheme
                                    )
                                else:
                                    cell.font = Font(color="FF0000")
                        # Ghi đè nội dung giải trình chi tiết
                        if resp_col is not None and resp_col > 0:
                            cell = get_target_cell(r_idx, resp_col)
                            cell.value = req.response_text or ""

            wb.save(result_stream)
        else:
            raise NotImplementedError(f"Extension {ext} is not supported for in-place overwrite.")

        # 3. Tải tệp tin kết quả lên MinIO rfp-results bucket
        result_bytes = result_stream.getvalue()
        safe_proj_name = re.sub(r'[^a-zA-Z0-9_\- ]+', '_', project.name)
        result_key = f"projects/{str(project.id)}/result/{safe_proj_name}_response{ext}"
        self.storage.upload_file("rfp-results", result_key, result_bytes, "application/octet-stream")

        # 4. Ghi nhận đường dẫn file kết quả vào Database
        project.result_file_minio_path = f"rfp-results/{result_key}"
        self.db.commit()
