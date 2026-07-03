# Tài Liệu Thiết Kế Kỹ Thuật: Giai Đoạn 7 - Kiểm Soát Toàn Vẹn Dữ Liệu & Audit Trail

Tài liệu này đặc tả chi tiết cơ chế bảo toàn tính toàn vẹn dữ liệu lâu dài giữa Hindsight và PostgreSQL, quy trình đối soát sâu và tự phục hồi (Self-Healing) băm nội dung, logic khôi phục phiên bản tuyến tính (Rollback), và cấu hình lưu trữ nhật ký kiểm toán hệ thống.

---

## 1. Tiến Trình Đối Soát Sâu & Tự Chữa Lành (Deep Reconciliation Cron)

Một tiến trình chạy ngầm (Celery Beat) chạy hàng ngày vào lúc thấp điểm (02:00 AM) để thực hiện đối soát và tự sửa lỗi:

### Quy trình hoạt động của Cron Job:
1. **Quét cơ sở dữ liệu**: Lấy danh sách toàn bộ tài liệu hãng đang hoạt động trong bảng `vendor_documents` (`is_archived = FALSE`).
2. **Đối soát sự tồn tại và tính nhất quán**:
   - Gửi yêu cầu tới Hindsight API để lấy chi tiết tài liệu theo `hindsight_doc_id`.
   - **Trường hợp A: Tài liệu không tồn tại trên Hindsight (Mất tri thức)**:
     - Kích hoạt luồng **Tự Chữa Lành (Self-Healing)**: Tải file raw từ MinIO (`vendor-docs` bucket) về đệm -> Gọi parser trích xuất văn bản -> Gửi API `/retain` lên Hindsight để nạp lại -> Lấy `hindsight_doc_id` mới và cập nhật lại vào PostgreSQL.
     - Ghi nhận sự kiện mức `WARNING` vào bảng `system_audit_logs`.
   - **Trường hợp B: Tài liệu tồn tại nhưng bị thay đổi nội dung (Lệch băm)**:
     - Tính toán lại mã băm SHA256 trên nội dung văn bản trích xuất hiện tại từ Hindsight.
     - So sánh với `file_hash` (mã băm tệp nhị phân gốc). *Lưu ý*: Vì băm tệp nhị phân gốc khác băm văn bản trích xuất, hệ thống sẽ thực hiện đối soát băm bằng cách tính lại băm của file thô trong MinIO, hoặc so sánh văn bản. Để chính xác tuyệt đối: Tiến trình tải file gốc từ MinIO về, băm SHA256 và so sánh với `file_hash` trong DB để chắc chắn file MinIO không bị lỗi. Đồng thời, lấy mẫu text từ Hindsight xem có bị rỗng/lỗi không. Nếu phát hiện lệch cấu trúc/mất dữ liệu text: Thực hiện nạp lại tài liệu từ MinIO lên Hindsight để tái tạo vector.
     - Ghi nhận sự kiện mức `ERROR` và chi tiết tự chữa lành vào bảng `system_audit_logs`.

---

## 2. Thiết Kế Nhật Ký Hệ Thống (`system_audit_logs`)

Bảng log này dùng để ghi nhận các lỗi kết nối, sự kiện đối soát, tự phục hồi hoặc các hành động xóa tài liệu nhạy cảm:

```sql
CREATE TABLE system_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type VARCHAR(100) NOT NULL, -- RECONCILIATION_HEALED, RECONCILIATION_FAILED, DOC_SOFT_DELETE
    severity VARCHAR(20) DEFAULT 'INFO', -- INFO, WARNING, ERROR
    message TEXT NOT NULL,
    details JSONB,                      -- Chi tiết lỗi hoặc ID tài liệu cũ/mới
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## 3. Logic Xóa Tài Liệu Hãng (Soft-Delete)

Để bảo toàn tính toàn vẹn dữ liệu cho các dự án cũ đã xuất bản (không bị lỗi thiếu tệp khi tải lại ZIP):
1. Khi có yêu cầu xóa tài liệu hãng trên UI, API Backend kiểm tra bảng `requirement_references`.
2. **Nếu tài liệu đang được sử dụng**:
   - Hệ thống từ chối xóa cứng, chuyển trạng thái `is_archived = TRUE` trong bảng `vendor_documents`.
   - Ẩn tài liệu này khỏi giao diện thư mục hãng trên UI và cấu hình Recall của các dự án mới. Dữ liệu trong MinIO và PostgreSQL vẫn được giữ nguyên để xuất file kết quả cho dự án cũ.
   - Ghi log sự kiện: `event_type = 'DOC_SOFT_DELETE'`.
3. **Nếu tài liệu chưa từng được sử dụng**:
   - Thực hiện xóa cứng (Hard-delete): Xóa bản ghi trong Postgres, xóa file vật lý trong MinIO, và gọi Hindsight API xóa tri thức để giải phóng bộ nhớ.

---

## 4. Logic Khôi Phục (Rollback) Phiên Bản Tuyến Tính

Đảm bảo nhật ký thay đổi đáp án của kỹ sư luôn liên tục và tuần tự tăng dần:
1. Khi kỹ sư chọn Version $K$ trong lịch sử đáp án của tiêu chí $X$ và nhấn "Rollback":
2. Backend đọc nội dung của Version $K$ từ bảng `requirement_history` (mức đáp ứng, mô tả đáp ứng).
3. Backend tạo ra một bản ghi lịch sử mới:
   - `version_number = current_version + 1`
   - `compliance_status`, `response_text` sao chép từ Version $K$.
   - `updated_by` = "Tên Kỹ sư (Rollback về V" + $K$ + ")". Ràng buộc `NOT NULL`.
4. Cập nhật lại bản ghi chính trong `project_requirements` với `current_version = current_version + 1`.

---

## 5. Kế Hoạch Xác Minh Giai Đoạn (Verification Plan)

### Kiểm thử tự động (Pytest Suite `tests/test_phase7_audit.py`)
1. **Kiểm thử Rollback tuyến tính**: Tạo V1, V2, V3. Rollback về V1. Kiểm tra xem DB có sinh ra bản ghi V4 với nội dung của V1 và giữ nguyên V2, V3 hay không.
2. **Kiểm thử Self-Healing**: Mock Hindsight API xóa mất tài liệu. Chạy task `reconciliation.py`. Xác nhận hệ thống tự động gọi MinIO download file, nạp lại Hindsight và ghi nhận sự kiện `RECONCILIATION_HEALED` vào bảng `system_audit_logs`.
3. **Kiểm thử Soft-Delete**: Thực hiện soft-delete tài liệu đang dùng. Chạy Recall trên bank hãng đó và xác nhận tài liệu đã bị soft-delete không xuất hiện trong ngữ cảnh thầu mới.
