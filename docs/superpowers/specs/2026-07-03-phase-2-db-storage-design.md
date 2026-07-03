# Tài Liệu Thiết Kế Kỹ Thuật: Giai Đoạn 2 - Cấu Trúc DB Schema & MinIO Client

Tài liệu này đặc tả chi tiết cấu hình cơ sở dữ liệu quan hệ (PostgreSQL) sử dụng SQLAlchemy ORM kết hợp Alembic để quản lý migration, và tích hợp S3-compatible client (boto3) kết nối với MinIO.

---

## 1. Thiết Kế Cơ Sở Dữ Liệu Quan Hệ (PostgreSQL Schema)

Toàn bộ các bảng sử dụng khóa chính là `UUID` để tăng tính bảo mật, tránh đoán thứ tự ID dự án hoặc khách hàng.

### A. Định nghĩa các bảng chính:

1. **Bảng `projects` (Quản lý dự án)**:
   - Lưu trữ siêu dữ liệu dự án, trạng thái (`PROCESSING`, `REVIEWING`, `APPROVED`, `COMPLETED`, `FAILED`), thời gian xử lý và liên kết đường dẫn file gốc/kết quả/tài liệu tham chiếu nén ZIP trong MinIO.
   - Thêm các cột: `total_rows` (Tổng số dòng yêu cầu thầu) và `processed_rows` (Số dòng đã được AI xử lý) để tối ưu việc theo dõi tiến trình (không cần chạy truy vấn COUNT nặng mỗi lần kiểm tra progress).

2. **Bảng `project_requirements` (Tiêu chí kỹ thuật RFP)**:
   - Lưu trữ các dòng yêu cầu kỹ thuật được trích xuất từ file RFP thô.
   - Trường `coordinate_metadata` dạng `JSONB` lưu thông tin tọa độ ô (cell coordinate) để phục vụ việc điền đáp án in-place về sau (ví dụ: `sheet_name`, `row_index`, `response_col`).

3. **Bảng `requirement_history` (Nhật ký phiên bản đáp án)**:
   - Ghi nhận lịch sử chỉnh sửa đáp án của kỹ sư.
   - Cột `updated_by` ràng buộc `NOT NULL` để làm audit trail rõ ràng (kể cả AI sửa thì ghi `AI_AGENT`).

4. **Bảng `vendor_documents` (Tài liệu đặc tả của hãng)**:
   - Quản lý đường dẫn file thô trong MinIO, ID tài liệu tương ứng trong Hindsight (`hindsight_doc_id`), mã băm tệp nhị phân thô `file_hash` (SHA256) và cờ soft-delete `is_archived` (mặc định `FALSE`).
   - *Mục đích của `file_hash`*: Lưu mã băm SHA256 của tệp nhị phân thô tải lên từ đầu. Được dùng để kiểm tra trùng lặp tệp sớm (Early Duplication Check) trước khi nạp để tránh tốn API key credits. Trong tiến trình đối soát chạy hàng ngày (Deep Reconciliation Cron), hệ thống cũng có thể tải file raw từ MinIO để băm so sánh nhằm kiểm tra tính toàn vẹn của tệp lưu trữ.

5. **Bảng `requirement_references` (Liên kết tham chiếu)**:
   - Bảng join liên kết khóa ngoại giữa `project_requirements` và `vendor_documents`. 
   - Đặt ràng buộc `ON DELETE RESTRICT` để chống xóa mất tài liệu hãng đang được sử dụng làm tham chiếu của bất kỳ dự án nào.

6. **Bảng `llamaparse_keys` (Quản lý API Keys LlamaParse)**:
   - Quản lý pool API key phục vụ xoay vòng khóa, trạng thái key (`ACTIVE`/`EXHAUSTED`) và thời gian khóa phục hồi (`rate_limit_reset_at`).

7. **Bảng `system_audit_logs` (Nhật ký hệ thống)**:
   - Ghi nhận lịch sử kiểm toán hệ thống, kết quả chạy cron đối soát định kỳ, các sự kiện tự phục hồi dữ liệu (Self-Healing) khi bị lệch băm, phục vụ cho giao diện quản trị Admin giám sát sức khỏe hệ thống.
   - Các trường chính: `id` (UUID), `event_type` (`RECONCILIATION_HEALED`, `RECONCILIATION_FAILED`, v.v.), `severity` (`INFO`, `WARNING`, `ERROR`), `message` (TEXT), `details` (`JSONB`), `created_at` (TIMESTAMP).

---

## 2. Thiết Kế Lưu Trữ MinIO Client (`MinIOStorage`)

Chúng ta sử dụng thư viện **`boto3`** với cấu hình S3-compatible để tương tác với máy chủ MinIO tự host.

### Lớp quản lý `MinIOStorage` (backend/storage/minio_client.py):
- **Khởi tạo kết nối**:
  ```python
  self.s3_client = boto3.client(
      's3',
      endpoint_url=endpoint_url,
      aws_access_key_id=access_key,
      aws_secret_access_key=secret_key,
      config=Config(signature_version='s3v4'),
      use_ssl=secure
  )
  ```
- **Hàm `upload_file(bucket_name, object_key, file_data, content_type) -> Tuple[str, str]`**: Tải file lên và trả về `(bucket_name, object_key)` riêng biệt. Bọc bởi `@retry` của `tenacity` để thử lại khi gặp lỗi mạng.
- **Hàm `download_file(bucket_name, object_key) -> bytes`**: Tải file từ MinIO về bộ đệm.
- **Hàm `delete_file(bucket_name, object_key)`**: Thực hiện xóa tệp. Do S3 delete là idempotent (lũy đẳng) luôn trả về 204 kể cả khi key không tồn tại, hàm sẽ không bắt lỗi "không tìm thấy key", chỉ sử dụng tenacity để retry lỗi mạng/kết nối.
- **Hàm `zip_files(files_to_zip: dict[str, bytes]) -> bytes`**: Gom danh sách tệp dưới dạng bytes thành một tệp ZIP duy nhất từ bộ nhớ đệm (In-memory), tuân thủ nguyên tắc Single Responsibility (không tự download file bên trong hàm).

---

## 3. Kế Hoạch Xác Minh Giai Đoạn (Verification Plan)

### A. Kiểm thử di cư cơ sở dữ liệu (Database Migration Tests)
- Chạy lệnh `alembic upgrade head` để xác nhận schema được khởi tạo thành công không lỗi cú pháp.

### B. Kiểm thử tự động (Pytest Suite `tests/test_phase2_db_storage.py`)
1. **Kiểm tra Integrity (RESTRICT)**: Thêm tài liệu hãng -> Liên kết tài liệu thầu -> Thử xóa tài liệu -> Đảm bảo ném lỗi `IntegrityError`.
2. **Kiểm tra updated_by NOT NULL**: Thêm lịch sử chỉnh sửa thiếu cột `updated_by` và đảm bảo DB từ chối.
3. **Kiểm tra MinIO Upload/Download/Delete**: Thực hiện tải file lên, tải xuống so sánh tính nhất quán dữ liệu, xóa file, và nén tệp ZIP từ bytes bộ nhớ đệm.
