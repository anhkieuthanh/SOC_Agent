# Tài Liệu Thiết Kế Kỹ Thuật: Giai Đoạn 5 - Logic RFP & Cơ Thế Bảo Toàn Định Dạng (In-place Edit)

Tài liệu này đặc tả chi tiết giải thuật truy xuất bộ nhớ Hindsight (Recall) kết hợp xếp hạng lại bằng Reranker tích hợp sẵn, logic gọi LLM gpt-oss-20B sinh câu trả lời đáp ứng kỹ thuật có cấu trúc trích dẫn nguồn, cơ chế tích hợp AI Responder bất đồng bộ trong Celery Worker, và cơ chế ghi đè dữ liệu trực tiếp bảo toàn định dạng file Word/Excel gốc.

---

## 1. Thiết Kế Cơ Sở Dữ Liệu & API Khởi Tạo Dự Án (Target Vendor Selection)

Để hệ thống biết chính xác cần truy vấn tri thức từ Hãng mục tiêu nào, chúng ta cần lưu trữ và cấu hình thông tin hãng mục tiêu trực tiếp trong Dự án.

### A. Cấu trúc DB Schema cập nhật:
*   **Bảng `projects`**: 
    *   Bổ sung cột: `target_vendor VARCHAR(100) NULL` (tên hãng mục tiêu, ví dụ: `Vertiv`, `Cisco`).

### B. Thiết kế API & UI:
1.  **API `POST /api/projects`**:
    *   Nhận tham số: `target_vendor` (chuỗi dạng Form field).
    *   Lưu vào cột `target_vendor` của bảng `projects`.
2.  **Giao diện UI (Dashboard Screen)**:
    *   Thêm thẻ `<select>` cho phép chọn hãng mục tiêu trong Modal Khởi tạo dự án mới.
    *   Gọi API `GET /api/vendors` để lấy danh sách thư mục hãng khả dụng và render thành các Option.

---

## 2. Thiết Kế Logic Phản Hồi AI (Recall & Generation Engine)

### A. Quy trình Recall & Rerank đa nguồn tích hợp sẵn:
Khi xử lý một dòng yêu cầu kỹ thuật thô trong Celery Worker:
1.  **Truy vấn đa nguồn**: Backend gửi câu truy vấn tới Hindsight API để gọi lệnh `Recall` tuần tự trên 3 nhóm Bank:
    *   Bank hãng mục tiêu: `vendor-{ten-hang}` (ví dụ: `vendor-vertiv`, `vendor-cisco`).
    *   Bank khách hàng mục tiêu: `customer-{ten-khach-hang}` (ví dụ: `customer-agribank`).
    *   Bank kinh nghiệm chung: `bank-experience`.
2.  **Khả năng phục hồi (Resilience)**:
    *   Nếu bất kỳ bank nào trong 3 bank chưa tồn tại (Hindsight trả về 404 hoặc lỗi không tìm thấy bank), hệ thống sẽ bắt ngoại lệ, bỏ qua bank đó và tiếp tục lấy dữ liệu từ các bank còn lại.
3.  **Cơ chế Rerank nội bộ**: Backend truyền tham số cấu hình rerank trong payload gọi API `/recall` của Hindsight. Hindsight Server tự động xếp hạng lại các đoạn văn bản thô, lọc ra 5 kết quả tốt nhất và trả về cho Backend.

### B. Cấu trúc Prompt và Định dạng Phản hồi (Structured Citation):
Gửi prompt chỉ thị chi tiết tới `gpt-oss-20B` yêu cầu trả về định dạng JSON nghiêm ngặt:
```json
{
  "compliance_status": "Đạt", 
  "response_text": "Thiết bị hỗ trợ đầy đủ tính năng X nhờ tích hợp công nghệ Y...",
  "citations": [
    {
      "vendor_document_id": "uuid_tai_lieu_1",
      "position": "Datasheet ASA 5500, Trang 14, Mục 3.2"
    }
  ]
}
```
Backend sẽ ánh xạ `vendor_document_id` tương ứng từ bảng `vendor_documents` và ghi nhận mối liên kết này vào bảng `requirement_references`.

---

## 3. Tích Hợp AI Responder Vào Celery Task

Để chạy tự động, worker không chỉ parse cấu trúc file RFP mà phải trực tiếp gọi AI Responder.

### Luồng xử lý trong Celery Task `process_rfp_task`:
1.  **Parse cấu trúc**: Đọc file thô từ MinIO và lưu các bản ghi `ProjectRequirement` thô (chưa có câu trả lời).
2.  **Vòng lặp AI Responder**:
    *   Lấy danh sách các requirement vừa tạo.
    *   Khởi tạo `AIResponder` và gọi `respond_to_requirement(req.id, target_vendor)` cho từng dòng thầu.
    *   Sau mỗi dòng hoàn thành:
        *   Cập nhật tăng `processed_rows` trực tiếp bằng câu lệnh cập nhật nguyên tử (Atomic Update).
        *   Hệ thống tự động đồng bộ tiến độ qua WebSockets để phản hồi real-time lên UI.
3.  **Hoàn tất**: Sau khi chạy xong toàn bộ các dòng, cập nhật trạng thái dự án thành `REVIEWING`.

---

## 4. Thiết Kế Cơ Chế Bảo Toàn Định Dạng (In-place Write Engine)

### A. Đối với Excel (`openpyxl`):
1.  Tải file RFP gốc từ MinIO về máy chủ.
2.  Kiểm tra `coordinate_metadata` trong database:
    *   Duyệt qua danh sách các dải ô gộp `ws.merged_cells.ranges`.
    *   Nếu tọa độ ô đích cần ghi đè nằm trong dải gộp, hệ thống sẽ tự động xác định ô gốc Top-Left (`min_row`, `min_col`) của dải gộp đó.
3.  Mở workbook, truy cập đúng sheet và ghi đè giá trị vào ô gốc Top-Left này. Thư viện `openpyxl` ghi đè giá trị dữ liệu nhưng giữ nguyên vẹn style (font family, font size, border, cell background color, formulas).

### B. Đối với Word (`python-docx`):
1.  Định vị ô đích trong bảng thông qua `table_index`, hàng `row_index` và cột tương ứng.
2.  **Logic bảo toàn font chữ của ô**:
    *   Hệ thống sẽ giữ nguyên đối tượng Paragraph của ô, xóa các Runs (đoạn text) hiện tại nhưng sao chép lại thuộc tính định dạng (font name, font size, bold, color, italic) của Run đầu tiên trong ô. Ghi đè văn bản mới vào Run đó và áp dụng lại đúng style đã sao chép.
    *   Loại bỏ các paragraph thừa khác để giữ ô sạch sẽ.

---

## 5. Kế Hoạch Xác Minh Giai Đoạn (Verification Plan)

### A. Kiểm thử tự động (Pytest Suite `tests/test_phase5_format.py`)
1.  **Kiểm thử Recall Rerank**: Gửi câu hỏi thầu, kiểm tra xem Hindsight có trả về các đoạn text đã được rerank đúng độ ưu tiên và trích dẫn được metadata gốc không.
2.  **Kiểm thử Excel Merged Cell In-place Write**: Ghi đè vào một ô gộp (merged cell) trong Excel, kiểm tra xem openpyxl có ghi chính xác vào ô gốc (Top-Left) và giữ nguyên định dạng gộp ô không.
3.  **Kiểm thử Word Style Preservation**: Ghi đè đáp án vào bảng Word có font chữ Arial, in đậm, màu xanh. Xác nhận file xuất ra vẫn giữ đúng định dạng này.

### B. Kiểm thử tích hợp Celery Task
1.  Kiểm tra xem khi kích hoạt dự án, Celery task có đi qua toàn bộ các dòng và tự động gọi `AIResponder` để tạo câu trả lời thay vì để trống không.
