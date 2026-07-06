# Đặc tả Thiết kế: Nhận diện Đề mục Tham chiếu bằng LLM (LLM Heading Citation)

## 1. Mục tiêu
Cải thiện tính chính xác của trường "Mục" (Heading) trong thông tin tham chiếu tài liệu hãng thầu. Thay vì sử dụng metadata heading thô được gán tĩnh theo từng trang vật lý của Hindsight (thường bị sai lệch hoặc quá chung chung), hệ thống sẽ sử dụng mô hình LLM đối chiếu để tự động phát hiện và trích xuất đề mục nhỏ nhất (Heading) chứa thông tin thầu từ văn bản cấu trúc Markdown.

---

## 2. Giải pháp kỹ thuật

### 2.1 Cấu hình Prompt tinh chỉnh và JSON Schema
Cập nhật hệ thống Prompt và cấu trúc JSON mong đợi tại hàm `process_requirement` trong [ai_responder.py](file:///Users/atif/Public/SOC_Agent/backend/services/ai_responder.py):

* **JSON Schema mới**:
  ```json
  {
    "compliance_status": "YES" | "NO" | "PARTIAL" | "NO_DATA",
    "refined_bid_spec": "...",
    "response_text": "...",
    "source_chunk_index": 0,
    "proven_heading": "## 4.2.1 Hỗ trợ giao thức Modbus"
  }
  ```

* **Yêu cầu đối với LLM**:
  1. LLM quét ngược lên phía trên đoạn văn bản được chọn để tìm tiêu đề gần nhất bắt đầu bằng ký tự `#` (định dạng Markdown heading).
  2. Nếu tiêu đề bắt đầu ở trang trước đó (không nằm trong đoạn trích), LLM suy luận ngữ cảnh dòng sản phẩm và nội dung để trả về tiêu đề chính xác của mục đó.
  3. Mặc định trả về `"Tổng quan"` nếu không xác định được.

### 2.2 Trích xuất và làm sạch đề mục ở Backend
* Khi nhận được kết quả JSON từ LLM, nếu có trường `proven_heading`, ta tiến hành làm sạch chuỗi:
  ```python
  proven_heading = llm_response.get("proven_heading", "")
  if proven_heading:
      # Loại bỏ các ký tự '#' và khoảng trắng thừa ở đầu
      best_ref_heading = re.sub(r'^(#+)\s*', '', proven_heading).strip()
  ```
* Bổ sung cơ chế Fallback: Nếu LLM gặp lỗi hoặc không trả về trường này, ta vẫn sử dụng metadata `heading` từ chunk Hindsight.

---

## 3. Kế hoạch kiểm thử & Xác minh

### 3.1 Unit Test
* Cập nhật file `tests/test_phase5_ai_responder.py` để bổ sung mock phản hồi LLM chứa `"proven_heading": "## 4.2.1 Modbus Support"`.
* Khẳng định kết quả: `req.reference_text` phải chứa đúng cụm từ `mục 4.2.1 Modbus Support` thay vì ký tự `#`.

### 3.2 Manual Verification
* Kích hoạt tiến trình phân tích lại trên dự án thầu thực tế.
* Kiểm tra hiển thị cột "Tài liệu tham chiếu" trên giao diện người dùng.
