# Thiết kế Phân dự án 2: Tải file thông minh & AI Tự động nhận diện cột (Giai đoạn 4)

Tài liệu này đặc tả thiết kế kỹ thuật cho Phân dự án 2 nhằm nâng cấp luồng tạo dự án, cho phép xem trước tệp RFP, tự động nhận diện cột tiềm năng và để người dùng tùy chỉnh bản đồ cột (`column_mapping`) chi tiết cho từng sheet/bảng.

---

## 1. Yêu Cầu và Gaps Cần Giải Quyết

1.  **Cột `column_mapping`**: Bảng `projects` thiếu cột lưu trữ cấu hình bản đồ cột do người dùng chỉ định.
2.  **Xem trước tệp (RFP Preview)**: Chưa có cơ chế đọc thử 5 hàng đầu tiên của Excel/Word để hiển thị xem trước trước khi tạo dự án.
3.  **Tùy chỉnh bản đồ cột**: Người dùng không thể chọn cột Yêu cầu, Đáp ứng, Giải trình cho từng sheet/bảng, và không thể bỏ qua (skip) các sheet phụ.
4.  **Tối ưu tải tệp tin và dọn dẹp**: Thiết kế luồng tải file 1 lần để tối ưu băng thông, đồng thời tự động dọn dẹp tệp tạm trên MinIO khi người dùng thay đổi tệp tin tải lên.

---

## 2. Giải Pháp Chi Tiết

### 2.1. Cập nhật Database Schema (Giai đoạn 4)
*   **Tệp tin**: [backend/database/models.py](file:///Users/atif/Public/SOC_Agent/backend/database/models.py)
*   **Trường thêm mới**: `column_mapping = Column(JSONB, nullable=True)` thuộc Model `Project`.
*   **Di cư (Migration)**: Tạo revision Alembic tương ứng để nâng cấp PostgreSQL.

### 2.2. API Preview & Column Detection (Giai đoạn 4)
*   **Endpoint**: `POST /api/projects/preview`
*   **Tham số**:
    *   `file: UploadFile = File(...)`
    *   `old_temp_file_path: Optional[str] = Query(None)` (Nếu người dùng chọn tệp tin khác sau khi đã preview, truyền đường dẫn cũ để xóa dọn dẹp).
*   **Luồng xử lý**:
    1.  Nếu có `old_temp_file_path`, thực hiện xóa tệp tạm đó khỏi MinIO.
    2.  Tải tệp tin mới lên MinIO tại đường dẫn: `rfp-requests/temp/{uuid}{ext}`.
    3.  Đọc 5 dòng đầu của mỗi Sheet (Excel) hoặc mỗi Bảng (Word).
    4.  Dự báo cột ứng viên qua `detect_columns(headers)`.
    5.  Trả về dữ liệu dạng JSON:
        ```json
        {
          "temp_file_path": "rfp-requests/temp/550e8400-e29b-41d4-a716-446655440000.xlsx",
          "items": [
            {
              "id": "sheet_Sheet1",
              "type": "excel",
              "name": "Sheet1",
              "headers": ["Yêu cầu kỹ thuật", "Đáp ứng", "Giải trình"],
              "preview_rows": [
                ["Dòng 1 Yêu cầu", "Đồng ý", "Giải trình chi tiết"]
              ],
              "candidate_mapping": {
                "req_col": 0,
                "status_col": 1,
                "resp_col": 2
              },
              "skip": false
            }
          ]
        }
        ```

### 2.3. API Tạo Dự Án & Xử lý Ghi đè Tệp (Giai đoạn 4)
*   **Endpoint**: `POST /api/projects`
*   **Tham số**: `name`, `customer_name`, `target_vendor`, `temp_file_path`, `column_mapping` (JSON string).
*   **Luồng xử lý**:
    1.  Tạo bản ghi `Project` mới với trạng thái `PROCESSING` và lưu `column_mapping` (JSON).
    2.  Copy tệp tin từ `temp_file_path` sang đường dẫn chính thức: `rfp-requests/{project_id}{ext}`.
    3.  **An toàn giao dịch**: Chỉ khi việc copy file hoàn tất và bản ghi DB được commit thành công, mới gọi xóa tệp tạm tại `temp_file_path` trên MinIO.
    4.  Kích hoạt Celery Task.

### 2.4. Cập nhật Celery Task `process_rfp_task` (Giai đoạn 5)
*   Worker đọc `project.column_mapping` từ database:
    *   Với mỗi sheet/bảng, kiểm tra cấu hình trong `column_mapping` theo khóa ID (`sheet_SheetName` hoặc `table_TableIndex`).
    *   Nếu cấu hình chỉ định `skip == true` $\rightarrow$ Bỏ qua không parse sheet/bảng này.
    *   Nếu có cấu hình cột $\rightarrow$ Sử dụng các chỉ số cột được chọn thay vì chạy heuristics tự động.
    *   Nếu không có cấu hình $\rightarrow$ Tự động fallback chạy bộ nhận diện heuristics mặc định để tương thích ngược.

### 2.5. Thiết kế Giao Diện Người Dùng (Giai đoạn 6)
*   **Create Project Modal**:
    *   **Bước 1**: Người dùng chọn file. Frontend gọi API `/preview`. Màn hình hiển thị trạng thái đang phân tích.
    *   **Bước 2**: Hiển thị bảng cấu hình bản đồ cột cho từng Sheet/Bảng:
        *   Tích chọn Phân tích hoặc Bỏ qua.
        *   Dropdown chọn cột ứng với Yêu cầu, Đáp ứng, Giải trình (các dropdown được map sẵn theo gợi ý AI).
    *   Nếu người dùng chọn tệp tin khác khi đang ở Bước 2, gọi lại API `/preview` truyền kèm `temp_file_path` hiện tại vào query parameter `old_temp_file_path` để dọn dẹp tệp cũ.

---

## 3. Kế Hoạch Xác Minh (Verification Plan)

### 3.1. Kiểm thử Tự động (Automated Tests)
*   Viết test case trong `tests/test_phase4_api.py` hoặc file test mới `tests/test_phase4_column_mapping.py` để xác thực:
    1.  API preview trả về chính xác cấu trúc preview và candidate mapping.
    2.  Gọi lại API preview kèm `old_temp_file_path` sẽ xóa tệp tin cũ trên MinIO thành công.
    3.  API tạo dự án di chuyển tệp thành công, lưu DB và kích hoạt Celery Task.
    4.  Task Celery sử dụng đúng bản đồ cột chỉ định và bỏ qua sheet được đánh dấu `skip: true`.

### 3.2. Kiểm thử Thủ công (Manual Verification)
*   Mở giao diện ứng dụng, tạo dự án mới, chọn file Excel có nhiều sheet, bỏ qua sheet 2, đổi cột ánh xạ của sheet 1, nhấn tạo dự án và xác nhận các yêu cầu thầu chỉ được trích xuất từ sheet 1 theo đúng cấu hình cột đã chọn.
