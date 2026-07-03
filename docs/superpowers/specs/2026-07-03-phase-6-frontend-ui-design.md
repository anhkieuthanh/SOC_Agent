# Tài Liệu Thiết Kế Kỹ Thuật: Giai Đoạn 6 - Xây Dựng Giao Diện UI

Tài liệu này đặc tả chi tiết giao diện người dùng (React SPA), bao gồm bố cục Dashboard, Giao diện Split-Screen Workspace, công nghệ ảo hóa bảng (Table Virtualization) và quy trình kiểm duyệt thay đổi (Review & Moderation Flow) trước khi chốt dự án.

---

## 1. Màn Hình 1: Dashboard Thống kê & Quản lý Dự án (Dashboard Screen)

Màn hình chính đóng vai trò là trung tâm kiểm soát dự án của doanh nghiệp:
- **Thống kê KPIs (Góc trên)**:
  - Tổng dự án, thống kê hãng phần cứng hay dùng, thời gian xử lý trung bình và chi phí API tích lũy.
- **Danh sách dự án (Bảng chính)**:
  - Hiển thị danh sách các dự án hiện có, trạng thái (`PROCESSING`, `REVIEWING`, `APPROVED`, `COMPLETED`), ngày tạo và tên khách hàng.
- **Nút "Thêm dự án mới"**:
  - Mở Dialog Popup nhập: Tên dự án, tên khách hàng, chọn các hãng mục tiêu. Khi hoàn thành, chuyển tiếp sang **Màn hình 2**.

---

## 2. Màn Hình 2: Không Gian Dự Án (Split-Screen Workspace)

Giao diện được chia thành 3 khu vực chức năng chính:

```
+---------------------------------------------------------------------------------+
| [Header] Khu vực kéo thả tải file RFP thô (DOCX, XLSX) (Full chiều ngang)       |
+---------------------------------------+-----------------------------------------+
| [Nửa trái: Chatbot AI]                | [Nửa phải: Bảng tương tác ảo hóa]       |
|                                       |                                         |
| - Khung chat hội thoại trao đổi.      | - Hiển thị danh sách yêu cầu.           |
| - Cho phép ra lệnh bằng giọng nói     | - Hỗ trợ ảo hóa (Table Virtualization)  |
|   hoặc văn bản để sửa dữ liệu.        |   bằng `react-window` để cuộn mượt.     |
|                                       | - **Quy trình kiểm duyệt (Review Flow)**:|
|                                       |   Các dòng được AI chỉnh sửa sẽ chuyển  |
|                                       |   sang màu vàng nhạt (Pending Review)   |
|                                       |   kèm 2 nút nhỏ: [Approve] / [Reject].  |
+---------------------------------------+-----------------------------------------+
| [Footer] Nút "Phê duyệt & Chốt đáp án" + Link tải file kết quả & tệp nén ZIP    |
+---------------------------------------------------------------------------------+
```

### Quy trình Kiểm duyệt và Phê duyệt thay đổi (AI Modification Review Flow):
1. Khi Kỹ sư gõ lệnh vào Chatbot bên trái (Ví dụ: *"Đổi dòng 5 sang dùng spec của Hãng B"*):
   - AI xử lý và gửi kết quả về qua WebSocket.
   - UI bên phải lập tức cập nhật giá trị của dòng 5, đồng thời thiết lập trạng thái của dòng này thành **`PENDING_REVIEW`** (hiển thị highlight nền màu vàng).
   - Xuất hiện nút tích xanh **[✓] (Approve)** và nút đỏ **[✗] (Reject)** ngay bên cạnh dòng đó.
2. **Kỹ sư tương tác**:
   - Nếu nhấn **[✓]**: Dòng chuyển sang màu xanh lá nhẹ rồi trở về trạng thái bình thường, dữ liệu được xác nhận lưu vào DB.
   - Nếu nhấn **[✗]**: Dòng tự động khôi phục (Rollback) lại giá trị của phiên bản trước đó (đọc từ `requirement_history`).
3. **Chốt dự án (Approve & Seal)**:
   - Hệ thống sẽ chỉ cho phép nhấn nút **"Phê duyệt & Chốt đáp án"** ở Footer khi toàn bộ các dòng `PENDING_REVIEW` đã được kỹ sư duyệt xong (không còn dòng nào màu vàng).

---

## 3. Khôi Phục Kết Nối (Resilience UI)

- **WebSocket Connection Manager**:
  - Giao diện UI mở kết nối WebSocket tới `/ws/projects/{id}` khi vào màn hình dự án.
  - Nếu WebSocket bị ngắt kết nối (`onclose`): UI tự động chuyển sang chế độ **Polling Fallback**, định kỳ gửi request `GET /api/projects/{id}/progress` mỗi 3 giây để cập nhật tiến trình xử lý song song và cập nhật bảng.
  - Hệ thống tự thử kết nối lại WebSocket sau mỗi 5 giây. Khi kết nối lại thành công, tắt chế độ HTTP Polling.

---

## 4. Kế Hoạch Xác Minh Giai Đoạn (Verification Plan)

### Kiểm thử thủ công (Manual Verification)
1. **Kiểm tra Review Flow**: Ra lệnh cho Chatbot sửa 3 dòng thầu cùng lúc. Xác nhận cả 3 dòng đều chuyển sang màu vàng và hiển thị nút Approve/Reject. Thử Approve 2 dòng và Reject 1 dòng để kiểm tra tính đúng đắn của dữ liệu.
2. **Kiểm tra Chặn Publish**: Xác nhận nút "Phê duyệt & Chốt đáp án" ở Footer bị disabled khi vẫn còn dòng có trạng thái `PENDING_REVIEW`.
3. **Kiểm tra Table Virtualization**: Tải file thầu chứa 500 dòng, thực hiện cuộn nhanh từ đầu đến cuối và kiểm tra xem FPS có giữ vững ở mức 60fps mà không bị giật lag hay không.
