# Thiết kế Phân dự án 3: Đóng gói ZIP Tài liệu Tham chiếu & Hiển thị Trích dẫn

Tài liệu này đặc tả thiết kế kỹ thuật cho Phân dự án 3, mở rộng endpoint Finalize để thu thập file gốc hãng đã trích dẫn, nén kèm file kết quả thành ZIP lưu trên MinIO, đồng thời bổ sung giao diện download và hiển thị tổng hợp tài liệu tham chiếu trên Workspace.

---

## 1. Yêu Cầu và Gaps Cần Giải Quyết

1. **ZIP đóng gói tài liệu tham chiếu**: Endpoint `POST /api/projects/{id}/finalize` hiện chỉ ghi đè in-place file kết quả, chưa thu thập file hãng đã trích dẫn để nén ZIP.
2. **API download ZIP**: Frontend không có endpoint tải file ZIP trực tiếp qua FastAPI (không expose MinIO ra ngoài).
3. **Hiển thị tổng hợp tài liệu trích dẫn**: Workspace chưa hiển thị danh sách tất cả tài liệu hãng được sử dụng làm nguồn tham chiếu trong dự án.

---

## 2. Giải Pháp Chi Tiết

### 2.1. Cập nhật Endpoint Finalize (`POST /api/projects/{id}/finalize`)

**Tệp tin**: [projects.py](file:///Users/atif/Public/SOC_Agent/backend/api/projects.py)

Luồng xử lý mới (mở rộng luồng hiện tại):

0. **Guard**: Kiểm tra `project.status == "APPROVED"`. Nếu status là `PROCESSING`, `REVIEWING`, hoặc bất kỳ giá trị nào khác → trả HTTP 400 `"Project must be in APPROVED status before finalizing. Current status: {status}"`. Điều này đảm bảo luồng trạng thái đúng thứ tự: `PROCESSING → REVIEWING → APPROVED → COMPLETED`, không cho phép nhảy cóc.
1. _(Đã có)_ Chạy `InPlaceOverwriter.overwrite_project_file()` — ghi đè file kết quả.
2. **Mới**: Thu thập danh sách `vendor_document_id` duy nhất từ bảng `requirement_references` thông qua bảng `project_requirements` của dự án hiện tại.
3. **Mới**: Với mỗi `vendor_document_id`, truy vấn bảng `vendor_documents` (bao gồm cả `is_archived = TRUE`) để lấy `minio_path` và `document_name`.
4. **Mới**: Tải file kết quả đã ghi đè từ MinIO (`result_file_minio_path`).
5. **Mới**: Tải tất cả file hãng tham chiếu từ MinIO bucket `vendor-docs`.
6. **Mới**: Sử dụng `MinIOStorage.zip_files()` để nén thành ZIP gồm:
   - File kết quả (gốc + đáp án đã ghi đè)
   - Thư mục `references/` chứa file hãng gốc
7. **Mới**: Upload ZIP lên bucket `rfp-results` với key `{project_id}_references.zip`.
8. **Mới**: Cập nhật `project.zip_file_minio_path` và chuyển trạng thái sang `COMPLETED`.

Response trả về mở rộng:
```json
{
  "success": true,
  "message": "Project finalized and ZIP created.",
  "result_file_minio_path": "rfp-results/{project_id}.xlsx",
  "zip_file_minio_path": "rfp-results/{project_id}_references.zip"
}
```

### 2.2. API Download ZIP (`GET /api/projects/{id}/download-zip`)

**Tệp tin**: [projects.py](file:///Users/atif/Public/SOC_Agent/backend/api/projects.py)

- Endpoint mới: `GET /api/projects/{project_id}/download-zip`
- Truy vấn `project.zip_file_minio_path` từ DB.
- Nếu chưa có ZIP → trả 404 "ZIP file not available. Please finalize the project first."
- Tải file ZIP từ MinIO qua `storage.download_file()`.
- Trả về `StreamingResponse` với `media_type="application/zip"` và header `Content-Disposition: attachment; filename="{project_name}_references.zip"`.

### 2.3. API Download File Kết Quả Đơn Lẻ (`GET /api/projects/{id}/download-result`)

**Tệp tin**: [projects.py](file:///Users/atif/Public/SOC_Agent/backend/api/projects.py)

- Endpoint mới: `GET /api/projects/{project_id}/download-result`
- Truy vấn `project.result_file_minio_path` từ DB.
- Nếu chưa có file → trả 404 "Result file not available."
- Trả về `StreamingResponse` với content type phù hợp (`.xlsx` hoặc `.docx`).

### 2.4. API Danh Sách Tài Liệu Tham Chiếu (`GET /api/projects/{id}/references`)

**Tệp tin**: [projects.py](file:///Users/atif/Public/SOC_Agent/backend/api/projects.py)

- Endpoint mới: `GET /api/projects/{project_id}/references`
- Truy vấn bảng `requirement_references` JOIN `vendor_documents` với điều kiện `requirement_references.requirement_id IN (SELECT id FROM project_requirements WHERE project_id = ?)`.
- Trả về danh sách duy nhất (DISTINCT) các tài liệu hãng:
```json
[
  {
    "id": "uuid",
    "vendor_name": "Cisco",
    "document_name": "Catalyst 9300 Datasheet.pdf",
    "usage_count": 5
  }
]
```

### 2.5. Frontend: Footer Tổng Hợp Tài Liệu Tham Chiếu & Nút Download

**Tệp tin**: [Workspace.tsx](file:///Users/atif/Public/SOC_Agent/frontend/src/components/Workspace.tsx)

Thêm phần footer trên Workspace hiển thị:

1. **Danh sách tài liệu hãng đã trích dẫn**: Gọi API `GET /api/projects/{id}/references`, hiển thị dạng bảng/tag cloud:
   - Tên tài liệu, hãng, số lần trích dẫn.
2. **Nút "Tải ZIP Tài Liệu"**: Chỉ hiện khi dự án đã `COMPLETED` hoặc `APPROVED`, gọi `GET /api/projects/{id}/download-zip`.
3. **Nút "Tải File Kết Quả"**: Gọi `GET /api/projects/{id}/download-result`.

**Tệp tin**: [Workspace.css](file:///Users/atif/Public/SOC_Agent/frontend/src/components/Workspace.css)

Thêm styling cho footer section: bảng tài liệu tham chiếu, nút download với icon, hover effects.

---

## 3. Kế Hoạch Xác Minh (Verification Plan)

### 3.1. Kiểm thử Tự động (Automated Tests)

1. Test endpoint finalize tạo ZIP chứa đúng file kết quả + file hãng tham chiếu.
2. Test endpoint download-zip trả về StreamingResponse đúng content type.
3. Test endpoint references trả về danh sách tài liệu duy nhất với usage_count.
4. Test finalize khi không có tài liệu tham chiếu (ZIP chỉ chứa file kết quả).

### 3.2. Kiểm thử Thủ công (Manual Verification)

- Mở Workspace → chốt dự án → xác nhận ZIP được tạo → nhấn tải ZIP → mở ZIP xác nhận chứa file kết quả + thư mục `references/`.
- Kiểm tra footer hiển thị đúng danh sách tài liệu đã trích dẫn.
