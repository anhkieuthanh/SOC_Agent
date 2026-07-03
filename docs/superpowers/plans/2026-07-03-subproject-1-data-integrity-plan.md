# Phân dự án 1: Toàn vẹn Dữ liệu & Quy trình nạp Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Triển khai thêm cột `content_hash` vào model `VendorDocument`, thực hiện bỏ qua LlamaParse trùng lặp nhị phân và nâng cấp cơ chế đối soát sâu để phát hiện và chữa lành lệch dữ liệu nhị phân hoặc văn bản trích xuất (có tự động cập nhật file_hash trong DB).

**Architecture:** Thêm cột DB bằng Alembic, thay đổi hàm `VendorDocumentIngestor.ingest_document` để tính băm văn bản Markdown, tối ưu `ingest_vendor_document_task` bằng cách tra cứu file_hash sớm, và cải tiến `reconcile_documents_task` để tải file từ MinIO, lấy document từ Hindsight, so sánh checksums, và tự chữa lành.

**Tech Stack:** Python, SQLAlchemy, Alembic, MinIO S3, Celery, LlamaParse v2

## Global Constraints

- Toàn bộ thay đổi phải tương thích với PostgreSQL và SQLite.
- Giữ nguyên các test cases hiện tại hoạt động bình thường.
- Đảm bảo xử lý lỗi tranh chấp và commit chính xác.

---

### Task 1: Cập nhật Database Schema & Migration

**Files:**
- Modify: `backend/database/models.py`
- Create: `backend/alembic/versions/2026_07_03_add_content_hash.py` (hoặc tên tự sinh từ Alembic)

**Interfaces:**
- Consumes: None
- Produces: Cột `content_hash` trên bảng `vendor_documents`

- [ ] **Step 1: Write the failing test**

Tạo file test mới `tests/test_phase2_content_hash.py`:
```python
from sqlalchemy import create_engine, inspect
from backend.database.config import Base
from backend.database.models import VendorDocument

def test_vendor_document_has_content_hash():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    inspector = inspect(engine)
    columns = [c["name"] for c in inspector.get_columns("vendor_documents")]
    assert "content_hash" in columns
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase2_content_hash.py -v`
Expected: FAIL with `AssertionError: assert 'content_hash' in columns` (hoặc lỗi thiếu cột).

- [ ] **Step 3: Write minimal implementation**

Thêm cột `content_hash` vào class `VendorDocument` trong [backend/database/models.py](file:///Users/atif/Public/SOC_Agent/backend/database/models.py):
```python
class VendorDocument(Base):
    __tablename__ = "vendor_documents"
    # ... các cột hiện tại
    content_hash = Column(String(64), nullable=True)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase2_content_hash.py -v`
Expected: PASS

- [ ] **Step 5: Generate and run Alembic Migration**

Tạo migration:
Run: `PYTHONPATH=. uv run --project backend alembic revision --autogenerate -m "add_content_hash_to_vendor_documents"`
Chạy migration:
Run: `PYTHONPATH=. uv run --project backend alembic upgrade head`
Expected: Tạo migration file thành công và nâng cấp cơ sở dữ liệu thành công.

- [ ] **Step 6: Commit**

```bash
git add backend/database/models.py tests/test_phase2_content_hash.py backend/alembic/versions/*_add_content_hash_to_vendor_documents.py
git commit -m "feat: add content_hash column to vendor_documents table"
```

---

### Task 2: Tính toán và lưu `content_hash` khi nạp tài liệu hãng

**Files:**
- Modify: `backend/services/vendor_ingestor.py`
- Modify: `tests/test_phase3_vendor_ingestor.py`

**Interfaces:**
- Consumes: Cột `content_hash` trong `VendorDocument`
- Produces: Bản ghi `VendorDocument` có chứa `content_hash` sau khi nạp thành công.

- [ ] **Step 1: Write the failing test**

Chỉnh sửa test `tests/test_phase3_vendor_ingestor.py` để khẳng định `content_hash` được lưu đúng mã băm:
```python
    # Trong test_ingestion_duplicate_check_and_parsing...
    db_doc = db_session.query(VendorDocument).filter(VendorDocument.file_hash == file_hash).first()
    assert db_doc is not None
    assert db_doc.content_hash == hashlib.sha256(b"# Rendered markdown text content").hexdigest()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase3_vendor_ingestor.py -v`
Expected: FAIL due to `AssertionError: assert None == '...'`

- [ ] **Step 3: Write minimal implementation**

Cập nhật `ingest_document` trong `backend/services/vendor_ingestor.py`:
```python
        # Sau khi gọi parse:
        content_hash = hashlib.sha256(parsed_markdown.encode('utf-8')).hexdigest()
        
        # Thêm content_hash vào bản ghi mới:
        new_doc = VendorDocument(
            vendor_name=vendor_name,
            document_name=document_name,
            minio_path=minio_path,
            hindsight_doc_id=hindsight_doc_id,
            file_hash=file_hash,
            content_hash=content_hash,
            ingestion_status="COMPLETED"
        )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase3_vendor_ingestor.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/vendor_ingestor.py tests/test_phase3_vendor_ingestor.py
git commit -m "feat: compute and store content_hash in vendor_ingestor"
```

---

### Task 3: Bỏ qua LlamaParse trùng file_hash sớm trong Celery Task

**Files:**
- Modify: `backend/worker/tasks.py`
- Create: `tests/test_phase3_duplicate_bypass.py`

**Interfaces:**
- Consumes: DB query `file_hash`
- Produces: Bản ghi hiện tại được chuyển thành `COMPLETED` và trỏ tới cùng `hindsight_doc_id` của bản ghi trùng lặp trước đó.

- [ ] **Step 1: Write the failing test**

Tạo file test `tests/test_phase3_duplicate_bypass.py` giả lập việc chạy task trên file trùng băm:
```python
import pytest
from unittest.mock import MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.database.config import Base
from backend.database.models import VendorDocument
from backend.worker.tasks import ingest_vendor_document_task

def test_ingest_duplicate_bypass():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        # Mock MinIOStorage
        # Đăng ký tệp gốc
        orig_doc = VendorDocument(
            id=None,
            vendor_name="TestVendor",
            document_name="original.txt",
            minio_path="bucket/orig.txt",
            hindsight_doc_id="hindsight_xyz",
            file_hash="dummy_hash_123",
            content_hash="content_hash_123",
            ingestion_status="COMPLETED"
        )
        db.add(orig_doc)
        
        # Đăng ký tệp thứ hai (đang chờ)
        second_doc = VendorDocument(
            vendor_name="TestVendor",
            document_name="second.txt",
            minio_path="bucket/second.txt",
            hindsight_doc_id=None,
            file_hash="pending_hash", # sẽ được cập nhật lại
            ingestion_status="PENDING"
        )
        db.add(second_doc)
        db.commit()

        # Mock download file từ MinIO trả về cùng bytes để sinh ra dummy_hash_123
        # Chạy task...
        # Kiểm tra xem second_doc.hindsight_doc_id có được set thành hindsight_xyz và status COMPLETED
    finally:
        db.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase3_duplicate_bypass.py -v`
Expected: FAIL

- [ ] **Step 3: Write minimal implementation**

Trong `ingest_vendor_document_task` ở [backend/worker/tasks.py](file:///Users/atif/Public/SOC_Agent/backend/worker/tasks.py):
```python
        # Tải file từ MinIO
        file_bytes = storage.download_file(bucket, key)
        
        # 1. Tính toán mã băm file_hash sớm
        file_hash = hashlib.sha256(file_bytes).hexdigest()
        doc.file_hash = file_hash
        db.commit()
        
        # 2. Kiểm tra trùng lặp tệp tin hoạt động khác đã COMPLETED
        duplicate = db.query(VendorDocument).filter(
            VendorDocument.file_hash == file_hash,
            VendorDocument.ingestion_status == "COMPLETED",
            VendorDocument.is_archived == False,
            VendorDocument.id != doc.id
        ).first()
        
        if duplicate:
            # Tái sử dụng kết quả, bỏ qua LlamaParse
            doc.hindsight_doc_id = duplicate.hindsight_doc_id
            doc.content_hash = duplicate.content_hash
            doc.ingestion_status = "COMPLETED"
            db.commit()
            return
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase3_duplicate_bypass.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/worker/tasks.py tests/test_phase3_duplicate_bypass.py
git commit -m "feat: implement early duplicate check and bypass in ingest task"
```

---

### Task 4: Tự Chữa Lành Sâu Trong Task Đối Soát

**Files:**
- Modify: `backend/worker/tasks.py`
- Modify: `tests/test_phase7_audit.py`

**Interfaces:**
- Consumes: `hindsight.get_document`, `storage.download_file`
- Produces: Đối chiếu và chữa lành lệch checksum, cập nhật `hindsight_doc_id`, `content_hash`, và `file_hash` mới vào PostgreSQL.

- [ ] **Step 1: Write the failing test**

Cập nhật `tests/test_phase7_audit.py` bổ sung case kiểm thử checksum lệch.
Ví dụ:
```python
def test_reconciliation_checksum_mismatch():
    # Setup bản ghi VendorDocument, MinIO mockup trả về tệp nhị phân có hash khác file_hash
    # Hoặc Hindsight client mockup trả về content_hash khác content_hash trong DB
    # Chạy reconcile_documents_task()
    # Xác nhận bản ghi tự chữa lành, cập nhật file_hash mới hoặc content_hash mới thành công
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase7_audit.py -v`
Expected: FAIL

- [ ] **Step 3: Write minimal implementation**

Trong `reconcile_documents_task` ở [backend/worker/tasks.py](file:///Users/atif/Public/SOC_Agent/backend/worker/tasks.py):
```python
        for doc in documents:
            try:
                # 1. Đối soát file nhị phân trên MinIO
                if not doc.minio_path or "/" not in doc.minio_path:
                    continue
                bucket, key = doc.minio_path.split("/", 1)
                file_bytes = storage.download_file(bucket, key)
                actual_file_hash = hashlib.sha256(file_bytes).hexdigest()
                
                file_hash_mismatch = (actual_file_hash != doc.file_hash)
                
                # 2. Đối soát tri thức Hindsight
                bank_id = get_bank_id_for_vendor(doc.vendor_name)
                hindsight_missing = False
                content_hash_mismatch = False
                
                try:
                    hindsight_doc = hindsight.get_document(doc.hindsight_doc_id, bank_id)
                    hindsight_content_hash = hindsight_doc.get("content_hash")
                    if hindsight_content_hash and doc.content_hash and hindsight_content_hash != doc.content_hash:
                        content_hash_mismatch = True
                except Exception as e:
                    if "404" in str(e):
                        hindsight_missing = True
                    else:
                        raise
                
                # 3. Kích hoạt chữa lành nếu lệch hoặc mất index
                if file_hash_mismatch or hindsight_missing or content_hash_mismatch:
                    # Chữa lành: nạp lại
                    doc.is_archived = True
                    db.commit()
                    
                    new_doc_id = ingestor.ingest_document(
                        vendor_name=doc.vendor_name,
                        document_name=doc.document_name,
                        file_data=file_bytes
                    )
                    
                    new_doc_rec = db.query(VendorDocument).filter(VendorDocument.id == new_doc_id).first()
                    if new_doc_rec:
                        doc.hindsight_doc_id = new_doc_rec.hindsight_doc_id
                        doc.content_hash = new_doc_rec.content_hash
                        # Cập nhật cả file_hash trong DB sang actual_file_hash mới tải từ MinIO
                        doc.file_hash = actual_file_hash
                        doc.is_archived = False
                        db.delete(new_doc_rec)
                        db.commit()
                        
                    log_audit_event_sync(
                        db,
                        event_type="RECONCILIATION_HEALED",
                        severity="WARNING",
                        message=f"Self-healed content/checksum mismatch for doc {doc.document_name}",
                        details={"document_id": str(doc.id), "file_hash_mismatch": file_hash_mismatch, "content_hash_mismatch": content_hash_mismatch}
                    )
            except Exception as e:
                # Log lỗi
```

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONPATH=. uv run --project backend pytest tests/test_phase7_audit.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/worker/tasks.py tests/test_phase7_audit.py
git commit -m "feat: implement self-healing with file_hash and content_hash checks in reconciliation"
```
