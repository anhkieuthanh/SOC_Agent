# Thiết kế Phân dự án 1: Toàn vẹn Dữ liệu & Quy trình nạp (Giai đoạn 2, 3 & 7)

Tài liệu này đặc tả thiết kế kỹ thuật cho Phân dự án 1 nhằm tăng cường tính toàn vẹn của dữ liệu tri thức, tránh trùng lặp tài nguyên/API credit LlamaParse, và thực hiện đối soát tự chữa lành (Self-Healing) thông minh.

---

## 1. Yêu Cầu và Gaps Cần Giải Quyết

1.  **Cột `content_hash`**: Model `VendorDocument` thiếu trường lưu trữ mã băm SHA256 của văn bản Markdown sau khi trích xuất.
2.  **Bỏ qua LlamaParse cho file trùng lặp**: Celery task `ingest_vendor_document_task` hiện tại gọi LlamaParse trực tiếp cho mọi tài liệu được upload mà không kiểm tra trùng lặp mã băm nhị phân (`file_hash`) ở đầu task, gây lãng phí API và tài nguyên tính toán.
3.  **Đối soát & Tự chữa lành sâu**: Task `reconcile_documents_task` chỉ bắt lỗi HTTP 404 để nạp lại, hoàn toàn không đối chiếu mã băm nhị phân của tệp gốc trên MinIO và mã băm văn bản trên Hindsight.
4.  **Cập nhật mã băm khi tự chữa lành**: Nếu tệp gốc trên MinIO bị sửa ngoài luồng (lệch `file_hash`), quy trình tự chữa lành sau khi nạp lại phải cập nhật `file_hash` mới vào DB để tránh vòng lặp đối soát vô hạn.

---

## 2. Giải Pháp Chi Tiết

### 2.1. Thay đổi Database Schema (Giai đoạn 2)
*   **Tệp tin**: [backend/database/models.py](file:///Users/atif/Public/SOC_Agent/backend/database/models.py)
*   **Trường thêm mới**: `content_hash = Column(String(64), nullable=True)` thuộc Model `VendorDocument`.
*   **Di cư (Migration)**: Tạo file di cư Alembic để thêm cột này vào PostgreSQL.

### 2.2. Kiểm tra trùng lặp sớm trong Task Ingestion (Giai đoạn 3)
*   **Tệp tin**: [backend/worker/tasks.py](file:///Users/atif/Public/SOC_Agent/backend/worker/tasks.py) trong task `ingest_vendor_document_task`
*   **Luồng xử lý**:
    1.  Tải bytes tệp tin từ MinIO.
    2.  Tính toán ngay lập tức: `current_file_hash = hashlib.sha256(file_bytes).hexdigest()`.
    3.  Cập nhật trường `file_hash` của bản ghi hiện tại thành `current_file_hash`.
    4.  Truy vấn cơ sở dữ liệu tìm bản ghi hoạt động khác có cùng `file_hash` ở trạng thái `COMPLETED` (`is_archived == False` và `id != current.id`).
    5.  Nếu tìm thấy bản ghi trùng lặp đã hoàn thành:
        *   Tái sử dụng: Gán `hindsight_doc_id` và `content_hash` từ bản ghi trùng lặp sang bản ghi hiện tại.
        *   Chuyển trạng thái bản ghi hiện tại thành `COMPLETED`.
        *   Lưu vào cơ sở dữ liệu và thoát sớm mà không gọi LlamaParse hay nạp Hindsight.

### 2.3. Cải tiến Task Đối Soát & Tự Chữa Lành Sâu (Giai đoạn 7)
*   **Tệp tin**: [backend/worker/tasks.py](file:///Users/atif/Public/SOC_Agent/backend/worker/tasks.py) trong task `reconcile_documents_task`
*   **Luồng đối soát và tự chữa lành**:
    1.  Duyệt qua từng `VendorDocument` đang hoạt động (`is_archived == False`).
    2.  **Đối soát tệp nhị phân trên MinIO**: Tải bytes tệp tin từ MinIO, tính SHA256 và so sánh với `doc.file_hash` trong DB.
    3.  **Đối soát văn bản Hindsight**: Gọi Hindsight API `get_document(doc.hindsight_doc_id)`.
        *   *Trường hợp 1 (Mất index - HTTP 404)*: Đánh dấu cần tự chữa lành do mất index tri thức.
        *   *Trường hợp 2 (Thành công)*: Lấy trường `"content_hash"` trong JSON phản hồi từ Hindsight và so sánh với `doc.content_hash` trong DB. Nếu lệch $\rightarrow$ Đánh dấu cần tự chữa lành.
    4.  **Kích hoạt Tự Chữa Lành (Self-Healing)**:
        *   Ghi log sự kiện audit `RECONCILIATION_HEALED` mức `WARNING`.
        *   Gọi pipeline phân tách cục bộ/LlamaParse để tạo văn bản Markdown mới từ bytes tải về từ MinIO.
        *   Đẩy tài liệu mới lên Hindsight để lấy `new_hindsight_doc_id`.
        *   **Bảo toàn đồng bộ**:
            *   Cập nhật `hindsight_doc_id = new_hindsight_doc_id`.
            *   Cập nhật `content_hash = new_content_hash`.
            *   **Quan trọng**: Nếu tự chữa lành do lệch mã băm tệp nhị phân trên MinIO, cập nhật cả `file_hash` trong DB thành mã băm mới đã tính toán ở Bước 2.
            *   Commit cập nhật để hoàn tất quy trình chữa lành.

---

## 3. Kế Hoạch Xác Minh (Verification Plan)

### 3.1. Kiểm thử Tự động (Automated Tests)
*   Viết test case trong `tests/test_phase7_audit.py` để giả lập:
    1.  Upload tệp trùng lặp và xác nhận task `ingest_vendor_document_task` hoàn thành sớm mà không gọi LlamaParse mock.
    2.  Giả lập lệch `file_hash` của MinIO, chạy task đối soát, xác nhận bản ghi tự chữa lành thành công và cập nhật lại `file_hash` mới vào DB.
    3.  Giả lập lệch `content_hash` của Hindsight, chạy task đối soát, xác nhận bản ghi tự chữa lành và cập nhật đúng `content_hash`.

### 3.2. Kiểm thử Thủ công (Manual Verification)
*   Deploy chạy thử thực tế bằng cách thay đổi nội dung file của hãng trực tiếp trên MinIO Console, sau đó trigger chạy task đối soát thông qua Celery Beat / CLI để quan sát log tự chữa lành hoàn chỉnh.
