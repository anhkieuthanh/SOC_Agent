import os
import io
import uuid
import re
from docx import Document
from docx.shared import RGBColor
from openpyxl import load_workbook
from openpyxl.styles import Font
from sqlalchemy.orm import Session
from backend.database.models import Project, ProjectRequirement, VendorDocument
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
            
            # Bản đồ theo dõi bảng đã được chèn cột để không chèn trùng lặp
            docx_inserted_tables = set()

            def insert_word_cell(row, after_col_idx):
                tc = row.cells[after_col_idx]._tc
                new_tc = tc.getparent().makeelement(tc.tag)
                # copy width
                tcPr = tc.get_or_add_tcPr()
                tcW = tcPr.first_child_found_in("w:tcW")
                if tcW is not None:
                    from copy import deepcopy
                    new_tc.get_or_add_tcPr().append(deepcopy(tcW))
                
                tc.addnext(new_tc)
                row._cells = None
                from docx.table import _Cell
                return _Cell(new_tc, row)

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
                    
                    if t_idx is not None and t_idx < len(doc.tables):
                        table = doc.tables[t_idx]
                        
                        # Xác định cột chèn
                        if t_idx not in docx_inserted_tables:
                            header_row = table.rows[0]
                            already_inserted = False
                            if status_col is not None and status_col + 1 < len(header_row.cells):
                                text_after = header_row.cells[status_col + 1].text.strip()
                                if "Thông số" in text_after or "tham chiếu" in text_after:
                                    already_inserted = True
                                    
                            if not already_inserted and status_col is not None:
                                # Chèn cho từng hàng
                                for row in table.rows:
                                    cell_bid = insert_word_cell(row, status_col)
                                    cell_ref = insert_word_cell(row, status_col + 1)
                                    
                                # Đặt tiêu đề header cho hàng 0
                                header_row = table.rows[0]
                                header_row.cells[status_col + 1].text = "Thông số kỹ thuật sản phẩm chào thầu"
                                header_row.cells[status_col + 2].text = "Tài liệu tham chiếu"
                                
                            docx_inserted_tables.add(t_idx)

                        # Ghi dữ liệu vào dòng tương ứng
                        if r_idx is not None and r_idx < len(table.rows):
                            row = table.rows[r_idx]
                            
                            # Hàm phụ ghi đè giữ style cho cell Word
                            def write_word_cell_preserving_style(cell, text, is_red=False):
                                if not cell.paragraphs:
                                    cell.text = text
                                    return
                                p = cell.paragraphs[0]
                                if p.runs:
                                    p.runs[0].text = text
                                    if is_red:
                                        p.runs[0].font.color.rgb = RGBColor(255, 0, 0)
                                    else:
                                        p.runs[0].font.color.rgb = None
                                    for r in list(p.runs[1:]):
                                        r._element.getparent().remove(r._element)
                                else:
                                    run = p.add_run(text)
                                    if is_red:
                                        run.font.color.rgb = RGBColor(255, 0, 0)
                                    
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

                            # Ghi trạng thái đáp ứng
                            if status_col is not None and 0 <= status_col < len(row.cells):
                                write_word_cell_preserving_style(row.cells[status_col], viet_status, is_red=is_red)
                            # Ghi Thông số đáp ứng
                            if status_col is not None and status_col + 1 < len(row.cells):
                                write_word_cell_preserving_style(row.cells[status_col + 1], req.bid_spec or "—")
                            # Ghi Tài liệu tham chiếu
                            if status_col is not None and status_col + 2 < len(row.cells):
                                write_word_cell_preserving_style(row.cells[status_col + 2], req.reference_text or "")
                                    
                # Trường hợp yêu cầu thầu là đoạn văn bản tự do
                elif meta_type == "paragraph":
                    p_idx = meta.get("paragraph_index")
                    if p_idx is not None and p_idx < len(doc.paragraphs):
                        p = doc.paragraphs[p_idx]
                        p.text = p.text + f"\n[{req.compliance_status}] {req.bid_spec or '—'} ({req.reference_text or ''})"

            doc.save(result_stream)

        elif ext in (".xlsx", ".xls"):
            wb = load_workbook(io.BytesIO(file_bytes))
            
            col_mapping = dict(project.column_mapping or {})
            inserted_sheets = set()
            
            # Helper sao chép style ô Excel
            def copy_cell_style(source_cell, target_cell):
                if source_cell.has_style:
                    from copy import copy
                    target_cell.font = Font(
                        name=source_cell.font.name,
                        size=source_cell.font.size,
                        bold=source_cell.font.bold,
                        italic=source_cell.font.italic,
                        color=source_cell.font.color,
                        underline=source_cell.font.underline,
                        strike=source_cell.font.strike,
                        vertAlign=source_cell.font.vertAlign,
                        scheme=source_cell.font.scheme
                    )
                    target_cell.border = copy(source_cell.border)
                    target_cell.fill = copy(source_cell.fill)
                    target_cell.alignment = copy(source_cell.alignment)
                    target_cell.number_format = source_cell.number_format

            for req in requirements:
                meta = req.coordinate_metadata
                if not meta or meta.get("type") != "excel":
                    continue
                    
                s_name = meta.get("sheet_name")
                r_idx = meta.get("row_index")
                status_col = meta.get("status_col")
                
                if s_name not in wb.sheetnames:
                    continue
                    
                ws = wb[s_name]
                sheet_key = f"sheet_{s_name}"
                sheet_config = col_mapping.get(sheet_key, {})
                
                # Xác định xem đã có cột được chèn chưa
                bid_spec_col = sheet_config.get("bid_spec_col", -1) + 1 if "bid_spec_col" in sheet_config else -1
                reference_col = sheet_config.get("reference_col", -1) + 1 if "reference_col" in sheet_config else -1
                
                if (bid_spec_col <= 0 or reference_col <= 0) and status_col and status_col > 0:
                    if s_name not in inserted_sheets:
                        ws.insert_cols(status_col + 1, amount=2)
                        
                        # Đặt tên header
                        header_bid = ws.cell(row=1, column=status_col + 1)
                        header_ref = ws.cell(row=1, column=status_col + 2)
                        header_bid.value = "Thông số kỹ thuật sản phẩm chào thầu"
                        header_ref.value = "Tài liệu tham chiếu"
                        
                        # Copy style từ ô header của Đáp ứng
                        orig_header = ws.cell(row=1, column=status_col)
                        copy_cell_style(orig_header, header_bid)
                        copy_cell_style(orig_header, header_ref)
                        
                        # Đồng bộ tọa độ trong DB cho các dòng thầu tiếp theo
                        for r_item in requirements:
                            m = r_item.coordinate_metadata
                            if m and m.get("type") == "excel" and m.get("sheet_name") == s_name:
                                new_m = dict(m)
                                modified = False
                                if new_m.get("req_col", 0) > status_col:
                                    new_m["req_col"] += 2
                                    modified = True
                                if new_m.get("spec_col", 0) > status_col:
                                    new_m["spec_col"] += 2
                                    modified = True
                                if modified:
                                    r_item.coordinate_metadata = new_m
                                    self.db.add(r_item)
                                    
                        # Cập nhật column_mapping của dự án
                        status_col_0 = status_col - 1
                        req_col_val = sheet_config.get("req_col", -1)
                        spec_col_val = sheet_config.get("spec_col", -1)
                        
                        if req_col_val > status_col_0:
                            sheet_config["req_col"] += 2
                        if spec_col_val > status_col_0:
                            sheet_config["spec_col"] += 2
                            
                        sheet_config["bid_spec_col"] = status_col_0 + 1
                        sheet_config["reference_col"] = status_col_0 + 2
                        col_mapping[sheet_key] = sheet_config
                        
                        project.column_mapping = col_mapping
                        self.db.add(project)
                        self.db.commit()
                        
                        self.db.refresh(req)
                        meta = req.coordinate_metadata
                        status_col = meta.get("status_col")
                        
                        inserted_sheets.add(s_name)
                        
                    # Lấy lại chỉ số cột sau khi chèn
                    bid_spec_col = status_col + 1
                    reference_col = status_col + 2

                # Tìm ô gốc của dải ô gộp
                def get_target_cell(row_idx, col_idx):
                    for merged_range in ws.merged_cells.ranges:
                        if merged_range.min_row <= row_idx <= merged_range.max_row and merged_range.min_col <= col_idx <= merged_range.max_col:
                            return ws.cell(row=merged_range.min_row, column=merged_range.min_col)
                    return ws.cell(row=row_idx, column=col_idx)

                # Ghi trạng thái Đáp ứng
                status_map = {
                    "YES": "Đáp ứng",
                    "NO": "Không đáp ứng",
                    "PARTIAL": "Đáp ứng 1 phần"
                }
                viet_status = status_map.get(req.compliance_status, req.compliance_status)
                is_red = req.compliance_status in ("NO", "PARTIAL")

                if status_col and status_col > 0:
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
                                color="FF0000"
                            )
                        else:
                            cell.font = Font(color="FF0000")
                            
                # Ghi Thông số đáp ứng
                if bid_spec_col and bid_spec_col > 0:
                    cell = get_target_cell(r_idx, bid_spec_col)
                    cell.value = req.bid_spec or "—"
                    status_cell = get_target_cell(r_idx, status_col) if status_col else None
                    if status_cell:
                        copy_cell_style(status_cell, cell)
                        cell.font = Font(
                            name=status_cell.font.name,
                            size=status_cell.font.size,
                            bold=status_cell.font.bold,
                            italic=status_cell.font.italic,
                            color=None
                        )
                        
                # Ghi Tài liệu tham chiếu
                if reference_col and reference_col > 0:
                    cell = get_target_cell(r_idx, reference_col)
                    cell.value = req.reference_text or ""
                    status_cell = get_target_cell(r_idx, status_col) if status_col else None
                    if status_cell:
                        copy_cell_style(status_cell, cell)
                        cell.font = Font(
                            name=status_cell.font.name,
                            size=status_cell.font.size,
                            bold=status_cell.font.bold,
                            italic=status_cell.font.italic,
                            color=None
                        )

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
