# Tài Liệu Thiết Kế Kỹ Thuật: Giai Đoạn 4 - Core Engine Xử Lý Bất Đồng Bộ & Theo Dõi Tiến Trình

Tài liệu này đặc tả cơ chế xử lý bất đồng bộ các file RFP thầu lớn sử dụng hàng đợi FastAPI + Celery + Redis, tích hợp bộ kiểm tra định dạng (Validation), AI nhận diện tiêu đề, và hệ thống thông báo tiến độ thông qua WebSockets và Polling Fallback.

---

## 1. Kiến Trúc Hàng Đợi & Xử Lý Song Song (Async Pipeline)

Để hệ thống không bị treo và có khả năng xử lý song song hàng trăm dòng yêu cầu kỹ thuật:

1. **FastAPI Validation (Luồng Đồng Bộ)**:
   - Ngay khi nhận yêu cầu, backend kiểm tra nhanh phần mở rộng tệp tin (chỉ cho phép `.docx`, `.xlsx`, `.xls`).
   - Thử mở tệp bằng `python-docx` hoặc `openpyxl`. Nếu tệp hỏng cấu trúc (corrupted), trả về `HTTP 400 Bad Request` lập tức.
   
2. **AI Header Detection & User Confirmation**:
   - Backend trích xuất 5 hàng đầu tiên, sử dụng heuristics/LLM đoán cột Yêu cầu (`requirement_col`), Đáp ứng (`compliance_col`), và Mô tả (`response_col`).
   - Trả về JSON map cột cho Frontend. Người dùng xác nhận hoặc điều chỉnh lại và bấm nút kích hoạt.
   
3. **Đẩy task vào Celery (Redis Broker)**:
   - Đẩy tệp thô vào MinIO `rfp-requests`.
   - Tạo bản ghi dự án trong database, thiết lập `status = 'PROCESSING'`.
   - Đẩy task `process_rfp_task(project_id, column_mapping)` vào Celery. Trả về mã dự án với `HTTP 202 Accepted` cho Client.

4. **Xử lý song song trong Celery**:
   - Celery worker tách tệp RFP thành từng dòng, cập nhật cột `total_rows` của dự án trong bảng `projects`.
   - Chia danh sách dòng thành các lô nhỏ (batches).
   - Thực thi xử lý đồng thời (parallel) gọi Recall Hindsight & LLM. Số luồng đồng thời được giới hạn bởi tham số `worker_concurrency` của Celery.
   - Bọc hàm gọi API LLM bằng decorator `@retry` của `tenacity` để xử lý lỗi Rate Limit (429) với cơ chế exponential backoff.

---

## 2. Thiết Kế Cơ Chế Theo Dõi Tiến Độ (Progress Tracking API)

Hệ thống cung cấp hai phương án lấy tiến độ song song để dự phòng sự cố mạng:

### A. API Trạng Thái (Polling HTTP Endpoint)
- **Endpoint**: `GET /api/projects/{project_id}/progress`
- **Logic xử lý**:
  - Truy vấn nhanh bảng `projects` để lấy trực tiếp `total_rows` và `processed_rows`.
  - Trả về tiến độ dạng JSON:
    ```json
    {
        "status": "PROCESSING",
        "total_rows": 500,
        "processed_rows": 230,
        "percentage": 46.0
    }
    ```

### B. WebSocket Server (Real-time updates)
- **Endpoint**: `/ws/projects/{project_id}`
- **Logic xử lý**:
  - Khi Celery worker hoàn thành xử lý một dòng thầu: Ghi dữ liệu đáp án vào bảng `project_requirements`.
  - Thực hiện tăng chỉ số `processed_rows` của bảng `projects` bằng câu lệnh **cập nhật nguyên tử (Atomic Update)** trực tiếp ở mức database để chống lỗi tranh chấp dữ liệu (Race Condition) từ các Celery workers xử lý song song:
    ```sql
    UPDATE projects SET processed_rows = processed_rows + 1 WHERE id = :project_id;
    ```
    *(Trong SQLAlchemy: `db.query(Project).filter(Project.id == project_id).update({Project.processed_rows: Project.processed_rows + 1})`)*
  - Backend phát tin nhắn chứa nội dung dòng đáp ứng vừa hoàn thành cùng tiến độ phần trăm cập nhật tới kết nối WebSocket của Client.
- **Cơ chế phục hồi (Progress Recovery)**:
  - Nếu kết nối WebSocket bị đứt nửa chừng (do mạng chập chờn hoặc reload trang), Client React sẽ tự động chuyển sang chế độ **Polling Fallback** (gọi endpoint `GET /progress` mỗi 3 giây) để giữ thanh tiến trình chạy liên tục, đồng thời định kỳ thử kết nối lại WebSocket.

---

## 3. Kế Hoạch Xác Minh Giai Đoạn (Verification Plan)

### A. Kiểm thử Tự Động (Pytest Suite `tests/test_phase4_async.py`)
1. **Kiểm tra File Validation**: Đẩy file rỗng hoặc file `.txt` đổi đuôi lên API, kiểm tra xem có nhận về HTTP 400 lập tức hay không.
2. **Kiểm tra Rate Limiting & Retry**: Giả lập API LLM trả về lỗi 429 hai lần liên tiếp, kiểm tra xem `tenacity` có tự động gọi lại lần thứ 3 và hoàn thành công việc hay không.
3. **Kiểm tra cập nhật Progress**: Chạy Celery worker giả lập xử lý 10 dòng thầu, kiểm tra xem trường `processed_rows` trong DB tăng đều đặn từ 0 đến 10.

### B. Kiểm thử Thủ Công (Manual Verification)
1. Tải lên file thầu Excel chứa 100 dòng.
2. Ngắt kết nối mạng của máy client để mô phỏng đứt WebSocket, kiểm tra tab Network của trình duyệt xem UI có tự chuyển sang Polling gọi API `GET /progress` hay không.
3. Bật Flower Dashboard (`http://localhost:5555`) để xác nhận tác vụ được chia lô chạy song song thành công trên các Celery workers.
