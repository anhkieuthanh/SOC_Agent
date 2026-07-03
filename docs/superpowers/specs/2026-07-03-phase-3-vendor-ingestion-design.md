# Tài Liệu Thiết Kế Kỹ Thuật: Giai Đoạn 3 - Pipeline Nạp Tài Liệu Hãng (LlamaParse Rotation)

Tài liệu này đặc tả chi tiết giải pháp nạp tài liệu hãng, thiết lập cơ chế tự động xoay vòng API key LlamaParse (LlamaParse Key Rotation), tích hợp Local Parser làm phương án dự phòng và kiểm soát trùng lặp tệp tin trước khi xử lý.

---

## 1. Quy Trình Nạp Tài Liệu Hãng (Vendor Ingestion Pipeline)

Quy trình nạp tài liệu hãng được điều phối bởi Backend FastAPI (endpoint `POST /api/vendors/upload`) theo sơ đồ tuần tự dưới đây:

```
[Nhận tệp tin và Vendor Name]
             |
             v
[Tính toán mã băm SHA256 nhị phân (file_hash)]
             |
             v
/-------------------------------------------------\
< Kiểm tra file_hash đã tồn tại trong Postgres? >
\-------------------------------------------------/
            /          \
     (Có)  /            \ (Không)
          v              v
   [Báo lỗi 409]  [Upload file thô lên MinIO vendor-docs]
   [Hủy tiến trình]      |
                         v
              [Gọi LlamaParse API Rotator]
                         | (Hết API Keys/Rate limit)
                         v
              [Fallback sang Local Parser]
                         |
                         v
              [Nạp văn bản vào Hindsight]
                         |
                         v
              [Lưu metadata vào Postgres]
```

---

## 2. Chi Tiết Các Thành Phần Xử Lý

### A. Cơ chế kiểm soát trùng lặp sớm (Early Duplication Check)
- Ngay khi nhận được tệp từ request HTTP: Backend đọc bytes nhị phân và tính mã băm SHA256 (`file_hash`).
- Đối soát trong bảng `vendor_documents` để tìm bản ghi có `file_hash` trùng khớp và `is_archived = FALSE`.
- **Mục tiêu**: Chặn tệp trùng lặp từ sớm để tránh lãng phí hạn ngạch API của LlamaParse (LlamaParse credits) và tài nguyên tính toán của LLM.

### B. Module xoay vòng API Keys (`LlamaParseRotator`)
- Đọc danh sách các key từ bảng `llamaparse_keys` (với các key mặc định được seed từ `.env` khi khởi tạo DB).
- Chọn key đầu tiên ở trạng thái `ACTIVE`.
- Gửi yêu cầu phân tách tài liệu tới LlamaParse Cloud.
- **Xử lý sự cố (Error Handling)**:
  - Nếu gặp lỗi `429 Too Many Requests` hoặc hết hạn ngạch: Đặt trạng thái key đó là `EXHAUSTED` và cập nhật `rate_limit_reset_at = CURRENT_TIMESTAMP + INTERVAL '24 hours'`.
  - Thực hiện đệ quy gọi lại với key tiếp theo.
  - Nếu **tất cả các key đều ở trạng thái `EXHAUSTED`**, trả về ngoại lệ `LlamaParseKeysExhaustedException` để kích hoạt bộ nạp cục bộ.

### C. Bộ nạp cục bộ (`LocalParser`)
- Sử dụng `Microsoft MarkItDown` kết hợp `PyMuPDF` để trích xuất text offline từ file thô được tải tạm từ MinIO.
- **Phạm vi**: Chỉ trích xuất văn bản từ tệp văn bản kỹ thuật số (digital), không tích hợp OCR (Tesseract) để tối ưu dung lượng hệ thống cài đặt cục bộ.

### D. Nạp tri thức và lưu trữ Metadata
- Gọi API `/retain` của Hindsight để đẩy văn bản đã trích xuất vào Memory Bank tương ứng có tên định dạng `vendor-{ten-hang}` (tự tạo bank nếu chưa có).
- Lưu thông tin tệp gồm `file_hash`, `hindsight_doc_id` và `minio_path` vào bảng `vendor_documents`.

---

## 3. Kế Hoạch Xác Minh Giai Đoạn (Verification Plan)

### A. Kiểm thử Tự Động (Pytest Suite `tests/test_phase3_parser.py`)
1. **Kiểm tra Chặn trùng lặp sớm (Early Block)**: Upload một tệp đã có sẵn, giả lập LlamaParse ném lỗi nếu bị gọi. Đảm bảo API trả về mã lỗi 409 mà không thực hiện gọi API LlamaParse.
2. **Kiểm thử Xoay vòng Key (Rotation)**: Mock LlamaParse API trả về mã lỗi 429 cho Key 1, kiểm tra xem Key 1 có bị chuyển sang `EXHAUSTED` và hệ thống tự động sử dụng Key 2 thành công hay không.
3. **Kiểm thử Fallback cục bộ (Local Fallback)**: Giả lập toàn bộ các key đều bị `EXHAUSTED`, nạp tài liệu và xác nhận hệ thống gọi sang `LocalParser` để hoàn tất tiến trình.
