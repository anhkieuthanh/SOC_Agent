# Phân dự án 2: Tải file thông minh & AI Tự động nhận diện cột Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Triển khai luồng tạo dự án 2 bước (Preview & Column Mapping), cập nhật database và backend APIs, sửa đổi logic trích xuất Celery Task và phát triển giao diện cấu hình cột trên Frontend.

**Architecture:** Bổ sung trường `column_mapping` vào PostgreSQL bằng Alembic, xây dựng API `/preview` trả về các dòng xem trước và gợi ý nhận diện cột đồng thời lưu trữ file tạm, cập nhật API tạo dự án để đổi tên file trên MinIO an toàn, cập nhật worker Celery sử dụng bản đồ cột hoặc bỏ qua các sheet được chọn, và thiết kế UI Wizard 2 bước trên Dashboard.

**Tech Stack:** Python, FastAPI, openpyxl, python-docx, SQLAlchemy, MinIO, Celery, React (TypeScript), TailwindCSS

## Global Constraints

- Toàn bộ backend APIs phải viết unit test đầy đủ (giả lập MinIO, DB và Celery).
- Đảm bảo tương thích ngược: nếu `column_mapping` là null, hệ thống tự động chạy nhận diện heuristics mặc định.
- Chỉ xóa tệp tạm trên MinIO sau khi đổi tên tệp chính thức và commit DB thành công.

---

### Task 1: Cập nhật Database Schema cho Project Column Mapping

**Files:**
- Modify: `backend/database/models.py`
- Create: `backend/alembic/versions/*_add_column_mapping_to_projects.py` (tự sinh từ Alembic)
- Create: `tests/test_phase4_column_mapping_schema.py`

**Interfaces:**
- Consumes: None
- Produces: Cột `column_mapping` (JSONB) trong bảng `projects`

- [ ] **Step 1: Write the failing test**

Tạo file test mới `tests/test_phase4_column_mapping_schema.py`:
```python
from sqlalchemy import create_engine, inspect
from backend.database.config import Base
from backend.database.models import Project

def test_project_has_column_mapping():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    inspector = inspect(engine)
    columns = [c["name"] for c in inspector.get_columns("projects")]
    assert "column_mapping" in columns
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase4_column_mapping_schema.py -v`
Expected: FAIL due to missing column.

- [ ] **Step 3: Write minimal implementation**

Thêm `column_mapping` vào class `Project` trong [backend/database/models.py](file:///Users/atif/Public/SOC_Agent/backend/database/models.py):
```python
class Project(Base):
    __tablename__ = "projects"
    # ...
    target_vendor = Column(String(100), nullable=True)
    column_mapping = Column(JSONB, nullable=True)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase4_column_mapping_schema.py -v`
Expected: PASS

- [ ] **Step 5: Generate and run Alembic Migration**

Tạo migration:
Run: `PYTHONPATH=.. uv run --project backend alembic revision --autogenerate -m "add_column_mapping_to_projects"`
Cwd: `/Users/atif/Public/SOC_Agent/backend`

Chạy migration:
Run: `PYTHONPATH=.. uv run --project backend alembic upgrade head`
Cwd: `/Users/atif/Public/SOC_Agent/backend`

Expected: Tạo và chạy migration thành công lên PostgreSQL.

- [ ] **Step 6: Commit**

```bash
git add backend/database/models.py tests/test_phase4_column_mapping_schema.py backend/alembic/versions/*_add_column_mapping_to_projects.py
git commit -m "feat: add column_mapping field to projects table and run migration"
```

---

### Task 2: Triển khai API Preview & Column Detection

**Files:**
- Modify: `backend/api/projects.py`
- Create: `tests/test_phase4_preview_api.py`

**Interfaces:**
- Consumes: `POST /api/projects/preview` nhận `file: UploadFile` và `old_temp_file_path: Optional[str] = Query(None)`
- Produces: JSON chứa `temp_file_path` và danh sách preview sheets/bảng.

- [ ] **Step 1: Write the failing test**

Tạo file test mới `tests/test_phase4_preview_api.py` để giả lập gọi API `/preview` với file Excel mẫu:
```python
import io
from fastapi.testclient import TestClient
from openpyxl import Workbook
from backend.main import app

def test_preview_endpoint():
    # Tạo excel giả lập
    wb = Workbook()
    ws = wb.active
    ws.append(["Yêu cầu thầu", "Khả năng đáp ứng", "Giải trình"])
    ws.append(["Hệ thống chạy 24/7", "Đồng ý", "Giải trình A"])
    
    file_stream = io.BytesIO()
    wb.save(file_stream)
    file_bytes = file_stream.getvalue()
    
    client = TestClient(app)
    response = client.post(
        "/api/projects/preview",
        files={"file": ("test.xlsx", file_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    )
    assert response.status_code == 200
    data = response.json()
    assert "temp_file_path" in data
    assert len(data["items"]) == 1
    assert data["items"][0]["name"] == "Sheet"
    assert data["items"][0]["headers"] == ["Yêu cầu thầu", "Khả năng đáp ứng", "Giải trình"]
    assert data["items"][0]["candidate_mapping"]["req_col"] == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase4_preview_api.py -v`
Expected: FAIL with HTTP 404.

- [ ] **Step 3: Write minimal implementation**

Xây dựng endpoint `POST /api/projects/preview` trong `backend/api/projects.py`:
- Validate file sử dụng `validate_rfp_file`.
- Khởi tạo `MinIOStorage`.
- Nếu có `old_temp_file_path`: xóa tệp tạm cũ bằng `storage.delete_file`.
- Lưu tệp mới lên MinIO tại: `rfp-requests/temp/{uuid}{ext}`.
- Đọc 5 dòng đầu và dự đoán cột:
  - Cho Excel: Dùng `load_workbook` đọc các sheets.
  - Cho Word: Dùng `Document` đọc các tables.
- Return JSON response.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase4_preview_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/api/projects.py tests/test_phase4_preview_api.py
git commit -m "feat: implement project preview and column detection API"
```

---

### Task 3: Triển khai API Tạo dự án bằng tệp tạm và Cột bản đồ

**Files:**
- Modify: `backend/api/projects.py`
- Create: `tests/test_phase4_create_project_with_mapping.py`

**Interfaces:**
- Consumes: `POST /api/projects` nhận `name`, `customer_name`, `target_vendor`, `temp_file_path`, `column_mapping` (Form fields)
- Produces: Bản ghi `Project` đã lưu, di chuyển file tạm sang file chính thức trên MinIO và xóa file tạm cũ.

- [ ] **Step 1: Write the failing test**

Tạo file test mới `tests/test_phase4_create_project_with_mapping.py` giả lập việc tạo dự án qua `temp_file_path`:
```python
# Test gửi yêu cầu POST /api/projects với temp_file_path và column_mapping JSON
# Khẳng định file được copy thành công trên MinIO và file tạm bị xóa.
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase4_create_project_with_mapping.py -v`
Expected: FAIL

- [ ] **Step 3: Write minimal implementation**

Cập nhật `POST /api/projects` nhận diện kiểu Form:
- Nhận diện tham số: `name`, `customer_name`, `target_vendor`, `temp_file_path: str = Form(...)`, `column_mapping: str = Form(...)`.
- Khởi tạo project trong DB.
- Tải tệp tạm từ MinIO `temp_file_path` và upload lại lên MinIO `rfp-requests/{project.id}{ext}`.
- Lưu project và commit.
- Sau khi commit thành công, gọi `storage.delete_file` để dọn dẹp `temp_file_path`.
- Kích hoạt Celery Task.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase4_create_project_with_mapping.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/api/projects.py tests/test_phase4_create_project_with_mapping.py
git commit -m "feat: update create project API to support temp_file_path and column_mapping"
```

---

### Task 4: Cập nhật Celery Task sử dụng Column Mapping và Skip logic

**Files:**
- Modify: `backend/worker/tasks.py`
- Modify: `tests/test_phase4_celery_task.py`

**Interfaces:**
- Consumes: Cấu hình `project.column_mapping`
- Produces: Trích xuất dòng thầu dựa vào chỉ số cột người dùng chỉ định, bỏ qua (skip) các sheet/bảng được cấu hình skip.

- [ ] **Step 1: Write the failing test**

Cập nhật `tests/test_phase4_celery_task.py` để mock project có cấu hình `column_mapping` bỏ qua Sheet 2 và sử dụng chỉ số cột tùy biến cho Sheet 1.
Khẳng định kết quả trích xuất chỉ chứa dữ liệu từ Sheet 1 với đúng chỉ số cột.

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase4_celery_task.py -v`
Expected: FAIL (bộ trích xuất cũ vẫn trích xuất cả Sheet 2 và dùng heuristics tự động).

- [ ] **Step 3: Write minimal implementation**

Trong `process_rfp_task` ở [backend/worker/tasks.py](file:///Users/atif/Public/SOC_Agent/backend/worker/tasks.py):
- Lấy `column_mapping` từ đối tượng `Project`.
- **Word table**:
  - Dùng ID dạng `table_{t_idx}` để tra cứu cấu hình.
  - Nếu `skip` là true, bỏ qua bảng.
  - Nếu có map cột, dùng `req_col`, `status_col`, `resp_col` thay vì gọi `detect_columns(headers)`.
- **Excel sheet**:
  - Dùng ID dạng `sheet_{sheet_name}` để tra cứu cấu hình.
  - Nếu `skip` là true, bỏ qua sheet.
  - Nếu có map cột, dùng `req_col + 1`, `status_col + 1`, `resp_col + 1` thay vì gọi `detect_columns(headers)`.
- Fallback: Nếu không có cấu hình `column_mapping`, chạy heuristics cũ bình thường.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase4_celery_task.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/worker/tasks.py tests/test_phase4_celery_task.py
git commit -m "feat: modify Celery parser to use custom column mappings and skip sheets"
```

---

### Task 5: Triển khai giao diện Tạo Dự án 2 bước (Wizard & Preview)

**Files:**
- Modify: `frontend/src/components/Dashboard.tsx`
- Modify: `frontend/src/components/Workspace.tsx` (nếu cần đổi tham số)

**Interfaces:**
- Consumes: API `POST /api/projects/preview` và `POST /api/projects`
- Produces: Màn hình Dashboard cho phép xem trước cấu trúc file, deselect sheet và chọn cột bằng hộp chọn.

- [ ] **Step 1: Write preview upload component**

Sửa đổi modal tạo dự án trong `Dashboard.tsx`:
- Bước 1: Cho phép nhập thông tin chung và upload file.
- Ngay khi file được chọn, tự động gọi API Preview. Lưu lại `temp_file_path` và danh sách preview items trong state.
- Hiển thị màn hình chờ loading khi đang tải và phân tích tệp.

- [ ] **Step 2: Write column configuration panel**

- Bước 2: Hiển thị bảng cấu hình:
  - Với mỗi sheet/bảng, render checkbox để bật/tắt `skip`.
  - Hiển thị bảng xem trước 5 hàng đầu tiên.
  - Render 3 dropdown select (Yêu cầu, Đáp ứng, Giải trình) hiển thị tên các cột hiện có, chọn mặc định theo `candidate_mapping`.
- Khi người dùng thay đổi file, gọi lại API Preview truyền kèm `temp_file_path` hiện tại làm `old_temp_file_path` để dọn dẹp tệp cũ.

- [ ] **Step 3: Call creation API with JSON mapping**

- Khi người dùng nhấn submit, gửi đầy đủ tham số kèm `temp_file_path` và `column_mapping` chuỗi JSON.
- Đảm bảo các bài kiểm thử frontend (nếu có) vẫn vượt qua.

- [ ] **Step 4: Verify UI flows in Browser**

- Mở ứng dụng, tạo dự án mới, chọn file, thực hiện ánh xạ và xác nhận tiến trình chạy trơn tru.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/components/Dashboard.tsx
git commit -m "feat: implement 2-step create project wizard with column mapping preview on frontend"
```
