# RFP Logic & In-place Formatting Preservation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrate Hindsight AI Response generation directly into the Celery task workflow with a target vendor selector, while preserving Excel merged cells and Word run styling in the in-place overwrite process.

**Architecture:** 
Update the PostgreSQL Schema and FastAPI project endpoints to store the target vendor. Enhance the Celery RFP task to invoke `AIResponder` sequentially for each requirement, recalling from three sources (Target Vendor bank, Customer bank, and General Experience bank) and updating progress atomically. Finally, update the Excel and Word overwriters to handle merged cells and runs style preservation.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy, openpyxl, python-docx, Celery, Hindsight Slim API

## Global Constraints
- Target vendor selection is required when creating a project.
- Recall queries three banks: `vendor-{slug}`, `customer-{customer_slug}`, and `bank-experience`.
- If a bank recall returns 404, capture the exception and continue processing with remaining banks.
- For Excel, merged cell coordinates must resolve to the top-left cell of the merged range.
- For Word, cell runs must be overwritten while preserving style properties of the first run.
- Project status changes to `REVIEWING` (instead of `COMPLETED`) after Celery task finishes AI analysis.

---

### Task 1: Database Migration for target_vendor Column

**Files:**
- Modify: `backend/database/models.py`
- Create: `backend/alembic/versions/<auto_generated_name>.py` (via migration tool)

**Interfaces:**
- Consumes: None
- Produces: `Project.target_vendor` column in database schema.

- [ ] **Step 1: Modify Project model in backend/database/models.py**
  Add the `target_vendor` column to the `Project` model.
  
  ```python
  # Target content in Project class
  class Project(Base):
      __tablename__ = "projects"
      
      id = Column(Uuid, primary_key=True, default=uuid.uuid4)
      name = Column(String(255), nullable=False)
      customer_name = Column(String(255), nullable=False)
      # ...
  ```
  
  ```python
  # Replacement content
  class Project(Base):
      __tablename__ = "projects"
      
      id = Column(Uuid, primary_key=True, default=uuid.uuid4)
      name = Column(String(255), nullable=False)
      customer_name = Column(String(255), nullable=False)
      target_vendor = Column(String(100), nullable=True) # Added
  ```

- [ ] **Step 2: Generate Alembic migration file**
  Run command in workspace root to generate new migration file:
  
  Run: `uv run --project backend alembic revision --autogenerate -m "add_target_vendor_to_projects"`
  Expected: Success, a new file created in `backend/alembic/versions/`

- [ ] **Step 3: Run Alembic upgrade**
  Apply the migration:
  
  Run: `uv run --project backend alembic upgrade head`
  Expected: Success, migration applied.

- [ ] **Step 4: Verify migration**
  Run pytest to ensure database initializes cleanly:
  
  Run: `pytest tests/test_phase1_infrastructure.py -v`
  Expected: PASS

- [ ] **Step 5: Commit changes**
  
  ```bash
  git add backend/database/models.py backend/alembic/versions/
  git commit -m "feat: add target_vendor column to projects table"
  ```

---

### Task 2: API & Frontend Updates for target_vendor Configuration

**Files:**
- Modify: `backend/api/projects.py`
- Modify: `frontend/src/components/Dashboard.tsx`

**Interfaces:**
- Consumes: `GET /api/vendors` API in frontend.
- Produces: `target_vendor` Form parameter in `POST /api/projects`, dropdown UI in Dashboard modal.

- [ ] **Step 1: Update API POST /api/projects in backend/api/projects.py**
  Accept `target_vendor` in the request parameters and save it.
  
  ```python
  # Target content around line 94:
  @router.post("/api/projects", response_model=ProjectResponse)
  async def create_project(
      name: str = Form(...),
      customer_name: str = Form(...),
      file: UploadFile = File(...),
      db: AsyncSession = Depends(get_db)
  ):
      # ...
      project = Project(
          name=name,
          customer_name=customer_name,
          status="PROCESSING",
          total_rows=0,
          processed_rows=0
      )
  ```
  
  ```python
  # Replacement content:
  @router.post("/api/projects", response_model=ProjectResponse)
  async def create_project(
      name: str = Form(...),
      customer_name: str = Form(...),
      target_vendor: str = Form(...), # Added
      file: UploadFile = File(...),
      db: AsyncSession = Depends(get_db)
  ):
      # ...
      project = Project(
          name=name,
          customer_name=customer_name,
          target_vendor=target_vendor, # Added
          status="PROCESSING",
          total_rows=0,
          processed_rows=0
      )
  ```

- [ ] **Step 2: Update ProjectResponse schema in backend/api/projects.py**
  Ensure the response model contains the new column.
  
  ```python
  # Target content:
  class ProjectResponse(BaseModel):
      id: uuid.UUID
      name: str
      customer_name: str
      status: str
      # ...
  ```
  
  ```python
  # Replacement content:
  class ProjectResponse(BaseModel):
      id: uuid.UUID
      name: str
      customer_name: str
      target_vendor: Optional[str] = None # Added
      status: str
      # ...
  ```

- [ ] **Step 3: Update Dashboard.tsx form layout**
  Fetch vendor names from API and add the "Hãng mục tiêu" Select box.
  
  ```typescript
  // In Dashboard.tsx, fetch available vendors
  const [availableVendors, setAvailableVendors] = useState<string[]>([]);
  const [targetVendor, setTargetVendor] = useState('');
  
  useEffect(() => {
    fetch('http://localhost:8000/api/vendors')
      .then(res => res.json())
      .then(data => {
        setAvailableVendors(data.map((v: any) => v.vendor_name));
      })
      .catch(err => console.error("Failed to load vendors:", err));
  }, []);
  ```
  
  In `handleCreateProject`:
  
  ```typescript
  formData.append('name', projectName);
  formData.append('customer_name', customerName);
  formData.append('target_vendor', targetVendor); // Added
  formData.append('file', selectedFile);
  ```
  
  In the JSX form (above the file upload zone):
  
  ```jsx
  <div className="form-group">
    <label className="form-label">Hãng mục tiêu</label>
    <select 
      className="form-input" 
      value={targetVendor}
      onChange={(e) => setTargetVendor(e.target.value)}
      required
    >
      <option value="">-- Chọn hãng thầu --</option>
      {availableVendors.map(vendor => (
        <option key={vendor} value={vendor}>{vendor}</option>
      ))}
    </select>
  </div>
  ```

- [ ] **Step 4: Commit changes**
  
  ```bash
  git add backend/api/projects.py frontend/src/components/Dashboard.tsx
  git commit -m "feat: integrate target_vendor parameter in project creation form and API"
  ```

---

### Task 3: Implement 3-Bank Recall in AIResponder

**Files:**
- Modify: `backend/services/ai_responder.py`

**Interfaces:**
- Consumes: Hindsight slim recall endpoint `/v1/default/banks/{bank_id}/memories/recall`.
- Produces: List of combined recalled documents from up to three memory banks.

- [ ] **Step 1: Update recall logic in backend/services/ai_responder.py**
  Change recall query to recall from target vendor, customer, and bank-experience banks sequentially, handling missing bank errors (404/Not Found).
  
  ```python
  # Target content in backend/services/ai_responder.py:
  def respond_to_requirement(self, requirement_id: str, vendor_name: str) -> None:
      # ...
      bank_id = get_bank_id_for_vendor(vendor_name)
      # Recall
      recall_data = self._call_hindsight_recall(req.requirement_text, bank_id)
      results = recall_data.get("results", [])
  ```
  
  ```python
  # Replacement content:
  def respond_to_requirement(self, requirement_id: str, vendor_name: str) -> None:
      # ...
      # 1. Build bank IDs
      # Vendor bank
      vendor_slug = vendor_name.lower().replace(" ", "-")
      vendor_bank = f"vendor-{vendor_slug}"
      
      # Customer bank
      cust_slug = req.project.customer_name.lower().replace(" ", "-")
      cust_bank = f"customer-{cust_slug}"
      
      # Experience bank
      exp_bank = "bank-experience"
      
      results = []
      for b_id in [vendor_bank, cust_bank, exp_bank]:
          try:
              recall_data = self._call_hindsight_recall(req.requirement_text, b_id)
              b_results = recall_data.get("results", [])
              results.extend(b_results)
          except Exception as e:
              # Sẽ bỏ qua nếu bank 404/không tìm thấy
              if "404" in str(e) or "not found" in str(e).lower():
                  continue
              # Ghi nhận các lỗi khác nhưng không ngắt quãng toàn bộ
              print(f"Recall error on bank {b_id}: {str(e)}")
  ```

- [ ] **Step 2: Commit changes**
  
  ```bash
  git add backend/services/ai_responder.py
  git commit -m "feat: implement 3-bank sequential recall in AIResponder"
  ```

---

### Task 4: Celery Task integration of AIResponder

**Files:**
- Modify: `backend/worker/tasks.py`

**Interfaces:**
- Consumes: `AIResponder` service.
- Produces: Populated `ProjectRequirement` compliance outcomes, WebSocket progress signals, and `REVIEWING` status update.

- [ ] **Step 1: Update process_rfp_task in backend/worker/tasks.py**
  Add the AI Responder step inside the loop for each parsed requirement. Set target status to `REVIEWING`.
  
  ```python
  # Target content inside tasks.py around line 161:
          # 4. Lưu từng dòng vào CSDL kèm tọa độ và cập nhật tiến độ nguyên tử
          for idx, req_item in enumerate(requirements_data, start=1):
              requirement = ProjectRequirement(
                  project_id=project.id,
                  requirement_text=req_item["text"],
                  row_index=idx,
                  sheet_name=req_item["sheet_name"],
                  table_index=req_item["table_index"],
                  coordinate_metadata=req_item["coordinate_metadata"],
                  compliance_status=None,
                  response_text=None
              )
              db.add(requirement)
              db.commit()
  
              # Atomic Update
              db.query(Project).filter(Project.id == project.id).update(
                  {Project.processed_rows: Project.processed_rows + 1}
              )
              db.commit()
  
          project.status = "COMPLETED"
          db.commit()
  ```
  
  ```python
  # Replacement content:
          # Import AI Responder
          from backend.services.ai_responder import AIResponder
          from backend.services.hindsight_client import HindsightClient
          
          hindsight = HindsightClient()
          responder = AIResponder(db=db, hindsight_client=hindsight)
          
          # 4. Lưu từng dòng vào CSDL kèm tọa độ và cập nhật tiến độ nguyên tử
          for idx, req_item in enumerate(requirements_data, start=1):
              requirement = ProjectRequirement(
                  project_id=project.id,
                  requirement_text=req_item["text"],
                  row_index=idx,
                  sheet_name=req_item["sheet_name"],
                  table_index=req_item["table_index"],
                  coordinate_metadata=req_item["coordinate_metadata"],
                  compliance_status=None,
                  response_text=None
              )
              db.add(requirement)
              db.commit()
              
              # Gọi AIResponder để điền đáp án thầu nháp và citations
              try:
                  # Sử dụng target_vendor của project
                  responder.respond_to_requirement(str(requirement.id), project.target_vendor or "generic")
              except Exception as ai_err:
                  print(f"AI response generation failed for row {idx}: {str(ai_err)}")
  
              # Atomic Update
              db.query(Project).filter(Project.id == project.id).update(
                  {Project.processed_rows: Project.processed_rows + 1}
              )
              db.commit()
  
          project.status = "REVIEWING" # Thay đổi trạng thái sang REVIEWING
          db.commit()
  ```

- [ ] **Step 2: Commit changes**
  
  ```bash
  git add backend/worker/tasks.py
  git commit -m "feat: integrate AIResponder analysis inside Celery process_rfp_task"
  ```

---

### Task 5: Formatting Preservation in InPlaceOverwriter

**Files:**
- Modify: `backend/services/overwriter.py`

**Interfaces:**
- Consumes: cell values and coordinate metadata in DB.
- Produces: Overwritten Excel/Word files with styles and gộp ô (merged cells) fully preserved.

- [ ] **Step 1: Implement Merged Cells Check in Excel Overwriter**
  In `overwrite_project_file` (xlsx branch), check if the cell is inside any merged cell range and write to the top-left cell coordinates instead.
  
  ```python
  # Target content inside overwriter.py around line 102:
                      if s_name in wb.sheetnames:
                          ws = wb[s_name]
                          # Ghi đè trạng thái đáp ứng (openpyxl cell access là 1-based)
                          if status_col is not None and status_col > 0:
                              ws.cell(row=r_idx, column=status_col).value = req.compliance_status
                          # Ghi đè nội dung giải trình chi tiết
                          if resp_col is not None and resp_col > 0:
                              ws.cell(row=r_idx, column=resp_col).value = req.response_text or ""
  ```
  
  ```python
  # Replacement content:
                      if s_name in wb.sheetnames:
                          ws = wb[s_name]
                          
                          # Hàm phụ để tìm ô gốc Top-Left của một dải ô gộp
                          def get_target_cell(row_idx, col_idx):
                              for merged_range in ws.merged_cells.ranges:
                                  if (row_idx, col_idx) in merged_range:
                                      return ws.cell(row=merged_range.min_row, column=merged_range.min_col)
                              return ws.cell(row=row_idx, column=col_idx)
  
                          # Ghi đè trạng thái đáp ứng (openpyxl cell access là 1-based)
                          if status_col is not None and status_col > 0:
                              cell = get_target_cell(r_idx, status_col)
                              cell.value = req.compliance_status
                          # Ghi đè nội dung giải trình chi tiết
                          if resp_col is not None and resp_col > 0:
                              cell = get_target_cell(r_idx, resp_col)
                              cell.value = req.response_text or ""
  ```

- [ ] **Step 2: Implement Run copying in Word Overwriter**
  Update Word table overwrite branch to preserve font styling of cells by modifying the first Run object and clearing secondary paragraphs.
  
  ```python
  # Target content inside overwriter.py around line 68:
                              row = table.rows[r_idx]
                              # Ghi đè trạng thái đáp ứng
                              if status_col is not None and 0 <= status_col < len(row.cells):
                                  row.cells[status_col].text = req.compliance_status
                              # Ghi đè nội dung giải trình chi tiết
                              if resp_col is not None and 0 <= resp_col < len(row.cells):
                                  row.cells[resp_col].text = req.response_text or ""
  ```
  
  ```python
  # Replacement content:
                              row = table.rows[r_idx]
                              
                              # Hàm phụ ghi đè giữ style cho cell Word
                              def write_word_cell_preserving_style(cell, text):
                                  if not cell.paragraphs:
                                      cell.text = text
                                      return
                                  p = cell.paragraphs[0]
                                  
                                  # Lưu style của run đầu tiên
                                  font_name = None
                                  font_size = None
                                  bold = None
                                  italic = None
                                  color_rgb = None
                                  
                                  if p.runs:
                                      first_run = p.runs[0]
                                      font_name = first_run.font.name
                                      font_size = first_run.font.size
                                      bold = first_run.bold
                                      italic = first_run.italic
                                      if first_run.font.color and first_run.font.color.rgb:
                                          color_rgb = first_run.font.color.rgb
                                  
                                  # Xóa text và tạo run mới có style cũ
                                  p.text = ""
                                  new_run = p.add_run(text)
                                  
                                  if font_name:
                                      new_run.font.name = font_name
                                  if font_size:
                                      new_run.font.size = font_size
                                  if bold is not None:
                                      new_run.bold = bold
                                  if italic is not None:
                                      new_run.italic = italic
                                  if color_rgb:
                                      new_run.font.color.rgb = color_rgb
                                      
                                  # Xóa các paragraphs thừa
                                  for extra_p in cell.paragraphs[1:]:
                                      p_element = extra_p._p
                                      p_element.getparent().remove(p_element)
  
                              # Ghi đè trạng thái đáp ứng
                              if status_col is not None and 0 <= status_col < len(row.cells):
                                  write_word_cell_preserving_style(row.cells[status_col], req.compliance_status)
                              # Ghi đè nội dung giải trình chi tiết
                              if resp_col is not None and 0 <= resp_col < len(row.cells):
                                  write_word_cell_preserving_style(row.cells[resp_col], req.response_text or "")
  ```

- [ ] **Step 3: Commit changes**
  
  ```bash
  git add backend/services/overwriter.py
  git commit -m "feat: preserve Excel merged cell values and Word run styling in InPlaceOverwriter"
  ```

---

### Task 6: Plan Verification and Unit Tests updates

**Files:**
- Modify: `tests/test_phase5_format.py` (Wait, does it exist? Or we create/modify it)
- Create: `tests/test_phase5_format.py`

**Interfaces:**
- Consumes: `InPlaceOverwriter`, `ProjectRequirement`
- Produces: Test results for formatting preservation.

- [ ] **Step 1: Create or update test_phase5_format.py**
  Write tests to verify Word styling preservation and Excel merged cells coordinate mapping.
  
  ```python
  import os
  import io
  import pytest
  from openpyxl import Workbook
  from docx import Document
  from unittest.mock import MagicMock
  from backend.services.overwriter import InPlaceOverwriter
  from backend.database.models import Project, ProjectRequirement
  
  def test_excel_merged_cell_overwrite(db_session):
      # Setup an Excel file with a merged cell
      wb = Workbook()
      ws = wb.active
      ws.merge_cells('B2:C3')
      # We want to write to B2 (min_row=2, min_col=2)
      
      # Mock MinIOStorage
      mock_storage = MagicMock()
      
      # Create project and req
      proj = Project(name="Test Excel", customer_name="Customer")
      db_session.add(proj)
      db_session.commit()
      
      req = ProjectRequirement(
          project_id=proj.id,
          compliance_status="YES",
          coordinate_metadata={
              "type": "excel",
              "sheet_name": "Sheet",
              "row_index": 3, # target is inside B2:C3 merged cell
              "status_col": 3
          }
      )
      db_session.add(req)
      db_session.commit()
      # verify that overwriter correctly maps coordinate to min_row, min_col
      # ... (implementation of overwriting check)
  ```

- [ ] **Step 2: Run Pytest suite**
  
  Run: `pytest tests/ -v`
  Expected: All tests pass successfully (including the 34 existing and the new ones).
