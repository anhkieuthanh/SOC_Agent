# Tài Liệu Thiết Kế Kỹ Thuật: Giai Đoạn 5 - Logic RFP & Cơ Thế Bảo Toàn Định Dạng (In-place Edit)

Tài liệu này đặc tả chi tiết giải thuật truy xuất bộ nhớ Hindsight (Recall) kết hợp xếp hạng lại bằng Reranker tích hợp sẵn, logic gọi LLM gpt-oss-20B sinh câu trả lời đáp ứng kỹ thuật có cấu trúc trích dẫn nguồn, và cơ chế ghi đè dữ liệu trực tiếp bảo toàn định dạng file Word/Excel gốc.

---

## 1. Thiết Kế Logic Phản Hồi AI (Recall & Generation Engine)

### A. Quy trình Recall & Rerank đa nguồn tích hợp sẵn:
Khi xử lý một dòng yêu cầu kỹ thuật thô:
1. Backend gửi câu truy vấn tới Hindsight API để gọi lệnh `Recall` đồng thời trên 3 nhóm Bank:
   - Bank hãng mục tiêu: `vendor-{ten-hang}`
   - Bank khách hàng hiện tại: `customer-{ten-khach-hang}`
   - Bank kinh nghiệm chung: `bank-experience`
2. **Cơ chế Rerank nội bộ**: Backend truyền tham số cấu hình rerank trong payload gọi API `/recall` của Hindsight. Hindsight Server (được cấu hình khóa API Cohere/BGE ở Giai đoạn 1) tự động tương tác với nhà cung cấp Reranker để xếp hạng lại 20-30 đoạn văn bản thô, lọc ra 5 kết quả tốt nhất và trả về cho Backend.
3. **Mục tiêu**: Giảm tải cho Backend, Backend không cần tích hợp client Reranker riêng.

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

## 2. Thiết Kế Cơ Chế Bảo Toàn Định Dạng (In-place Write Engine)

### A. Đối với Excel (`openpyxl`):
1. Tải file RFP gốc từ MinIO về máy chủ.
2. Kiểm tra `coordinate_metadata` trong database:
   - Nếu tọa độ ô đích nằm trong vùng ô gộp (`merged_cells`), hệ thống dùng API `openpyxl` để tìm tọa độ của ô gốc (Top-Left Cell) trong vùng gộp đó.
3. Mở workbook, truy cập đúng sheet và ghi đè giá trị vào ô gốc. Thư viện `openpyxl` ghi đè giá trị dữ liệu nhưng giữ nguyên vẹn style (font family, font size, border, cell background color, formulas).

### B. Đối với Word (`python-docx`):
1. Định vị ô đích trong bảng thông qua `table_index`, hàng `row_index` và cột tương ứng.
2. **Logic bảo toàn font chữ của ô**:
   - Nếu ghi đè trực tiếp bằng `cell.text = new_text`, thư viện `python-docx` sẽ xóa sạch định dạng font chữ của ô đó.
   - **Giải pháp**: Hệ thống sẽ giữ nguyên đối tượng Paragraph của ô, xóa các Runs (đoạn text) hiện tại nhưng sao chép lại thuộc tính định dạng (font name, font size, bold, color, italic) của Run đầu tiên trong ô. Ghi đè văn bản mới vào Run đó và áp dụng lại đúng style đã sao chép.

---

## 3. Kế Hoạch Xác Minh Giai Đoạn (Verification Plan)

### A. Kiểm thử tự động (Pytest Suite `tests/test_phase5_format.py`)
1. **Kiểm thử Recall Rerank**: Gửi câu hỏi thầu, kiểm tra xem Hindsight có trả về các đoạn text đã được rerank đúng độ ưu tiên và trích dẫn được metadata gốc không.
2. **Kiểm thử Excel Merged Cell In-place Write**: Ghi đè vào một ô gộp (merged cell) trong Excel, kiểm tra xem openpyxl có ghi chính xác vào ô gốc (Top-Left) và giữ nguyên định dạng gộp ô không.
3. **Kiểm thử Word Style Preservation**: Ghi đè đáp án vào bảng Word có font chữ Arial, in đậm, màu xanh. Xác nhận file xuất ra vẫn giữ đúng định dạng này.
