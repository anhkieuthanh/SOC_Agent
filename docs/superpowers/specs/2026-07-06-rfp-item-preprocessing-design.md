# Thiết kế: Tiền xử lý chọn Hạng mục thầu và cấu hình Hãng & Model tham chiếu

Tài liệu này đặc tả thiết kế kỹ thuật cho tính năng Tiền xử lý tệp RFP trước khi làm đáp ứng kỹ thuật. Tính năng này cho phép người dùng xem trước tệp RFP có bao nhiêu hạng mục (sheets/tables), lựa chọn hạng mục nào để làm đáp ứng thầu, đồng thời điền Hãng và Model tham chiếu riêng biệt cho từng hạng mục để tối ưu hóa kết quả AI truy vấn từ cơ sở tri thức Hindsight.

## 1. Yêu cầu nghiệp vụ

1. **Hiển thị số lượng hạng mục**: Khi tải lên tệp RFP, hệ thống phân tích cấu trúc và hiển thị danh sách các Hạng mục (tương ứng với các Sheet trong Excel hoặc Bảng biểu trong Word).
2. **Lựa chọn hạng mục**: Người dùng bật/tắt (Phân tích / Bỏ qua) từng Hạng mục để quyết định có chạy đáp ứng kỹ thuật cho Hạng mục đó hay không.
3. **Cấu hình Hãng và Model tham chiếu bắt buộc**:
   - Đối với mỗi Hạng mục được chọn **Phân tích**, người dùng phải chọn **Hãng** (từ danh sách hãng có sẵn trên hệ thống) và điền **Model** (chuỗi ký tự). Hai trường này là bắt buộc nhập, không được phép bỏ trống.
   - Để giảm thiểu thao tác thủ công, hệ thống tự động điền sẵn Hãng & Model mặc định (lấy từ thông tin chung của dự án nhập ở Bước 1) vào tất cả các Hạng mục khi chuyển sang Bước 2. Người dùng có thể tùy ý sửa đổi.
   - Nếu có bất kỳ Hạng mục nào được bật nhưng chưa điền đủ Hãng hoặc Model, nút "Bắt đầu phân tích" sẽ bị khóa (hoặc hiển thị cảnh báo validation).

## 2. Giải pháp kỹ thuật

### Khái quát luồng xử lý (Data Flow)

```mermaid
graph TD
    A[User tải file RFP & Nhập thông tin chung] --> B[Backend trả về danh sách Sheet/Table & gợi ý Cột]
    B --> C[FE tự động điền Hãng & Model chung vào cấu hình từng Hạng mục]
    C --> D[User chọn Hạng mục, sửa Hãng/Model riêng cho từng Hạng mục]
    D --> E{Kiểm tra điền đủ Hãng/Model?}
    E -- Trống --> F[Hiển thị cảnh báo & Khóa nút gửi]
    E -- Đầy đủ --> G[User click Bắt đầu phân tích]
    G --> H[POST /api/projects gửi column_mapping kèm Hãng/Model riêng]
    H --> I[Celery Task: process_rfp_task khởi chạy]
    I --> J[Quét từng Hạng mục, đọc cấu hình Hãng/Model riêng biệt]
    J --> K[Gọi AIResponder.respond_to_requirement với Hãng/Model riêng của Hạng mục]
    K --> L[AI truy vấn Hindsight Bank tương ứng và xếp hạng theo Model tham chiếu]
```

### Chi tiết thay đổi cấu trúc dữ liệu (`column_mapping`)

Chúng ta mở rộng cấu trúc JSON của trường `column_mapping` trong bảng `projects` để lưu thông tin hãng (`vendor`) và các model (`models` dạng chuỗi phân tách bởi dấu phẩy) của từng Hạng mục:

```typescript
// Cấu trúc column_mapping mới
Record<string, {
  req_col: number;      // Chỉ số cột Yêu cầu kỹ thuật
  status_col: number;   // Chỉ số cột Trạng thái đáp ứng
  resp_col: number;     // Chỉ số cột Giải trình thông số
  skip: boolean;        // Bỏ qua (true) hay Phân tích (false)
  vendor: string;       // Tên hãng tham chiếu (bắt buộc nếu skip=false)
  models: string;       // Danh sách model tham chiếu (bắt buộc nếu skip=false)
}>
```

---

## 3. Chi tiết thực hiện

### 3.1. Frontend (`frontend/src/components/Dashboard.tsx`)

* **State**: Cập nhật kiểu dữ liệu của `columnMappings` state để hỗ trợ lưu `vendor` và `models`.
* **Khởi tạo (Default Initialization)**: Khi nhận kết quả preview từ backend, duyệt qua từng item và gán mặc định:
  * `vendor`: Giá trị của `targetVendor` (Hãng sản xuất mục tiêu đã chọn ở Bước 1).
  * `models`: Giá trị của `targetModels` (Model mục tiêu nhập ở Bước 1).
* **Validation**:
  * Viết hàm kiểm tra tính hợp lệ của `columnMappings`. Duyệt qua tất cả các item có `skip === false`. Nếu có bất kỳ item nào có `!vendor.trim()` hoặc `!models.trim()`, hàm trả về `false`.
  * Ràng buộc nút **"Bắt đầu phân tích"** ở Bước 2 dựa trên kết quả của hàm validation này. Nếu không hợp lệ, hiển thị thông báo lỗi màu đỏ ngay phía trên các nút hành động.
* **Giao diện cấu hình**:
  * Tại mỗi card Hạng mục (nếu `skip === false`), bên dưới phần chọn cột, bổ sung thêm:
    * Ô chọn Hãng (Select Dropdown): Lấy danh sách từ `availableVendors` đã nạp từ API.
    * Ô nhập Model (Input Text): Cho phép nhập danh sách model.

### 3.2. Backend Task (`backend/worker/tasks.py`)

* Trong hàm Celery Task `process_rfp_task`:
  * Khi duyệt qua các dòng của một Sheet/Table, xác định khóa Hạng mục tương ứng (`sheet_SheetName` hoặc `table_TableIndex`).
  * Trích xuất `vendor` và `models` của Hạng mục đó từ `project.column_mapping` (nếu trống hoặc không tìm thấy, fallback về `project.target_vendor` hoặc `"generic"`).
  * Khi gọi `responder.respond_to_requirement`, truyền đúng Hãng tham chiếu riêng biệt này làm đối số `vendor_name`.

### 3.3. Backend AI Service (`backend/services/ai_responder.py`)

* Trong hàm `respond_to_requirement`:
  * Xác định `models` riêng của Hạng mục thầu bằng cách đọc `column_mapping` của `project` dựa trên `requirement.sheet_name` hoặc `requirement.table_index`.
  * Nếu không có cấu hình riêng, fallback về `project.target_models`.
  * Tách danh sách model này thành danh sách các chuỗi viết thường để tìm kiếm và xếp hạng các kết quả trả về từ Hindsight (như logic lọc model hiện tại).

---

## 4. Kế hoạch kiểm thử (Verification Plan)

### Kiểm thử tự động (Automated Tests)
* Cập nhật unit test `tests/test_phase4_create_project_with_mapping.py` để bổ sung Hãng & Model vào column_mapping và kiểm tra việc lưu trữ đúng cấu trúc vào DB.
* Cập nhật unit test `tests/test_phase5_ai_responder.py` để mô phỏng một yêu cầu thầu thuộc Hạng mục thầu có Hãng và Model riêng, kiểm tra xem AIResponder có nhận đúng Hãng và Model riêng này để thực hiện truy vấn và lọc tri thức hay không.

### Kiểm thử thủ công (Manual Verification)
* Chạy frontend & backend tại local.
* Tải lên một tệp RFP mẫu (Excel/Word).
* Tại Bước 2 của Wizard, đổi Hãng/Model của một hạng mục bất kỳ khác với hãng chung của dự án.
## 5. Cập nhật thiết kế: Xử lý lô (Batch) & Ràng buộc Model nghiêm ngặt

Tính năng được cải tiến và cập nhật luồng xử lý kỹ thuật như sau:

### 5.1. Ràng buộc Model & Xử lý khi thiếu thông tin tham chiếu
* **Loại bỏ Dự phòng toàn cục**: Hệ thống không sử dụng `project.target_models` làm fallback nếu cấu hình hạng mục thầu trống. Chỉ sử dụng danh sách model được chỉ định cụ thể cho từng hạng mục ở Bước 2.
* **Xử lý Không khớp (No Match)**:
  * Nếu một hạng mục không có model nào được cấu hình, hoặc:
  * Kết quả truy vấn Hindsight Recall của hãng trả về nhưng không chứa bất kỳ từ khóa nào tương khớp với danh sách model đã chọn của hạng mục đó (không xác định được `best_item`).
  * Hệ thống sẽ trả về trạng thái lỗi thiếu thông tin và hướng dẫn người dùng bổ sung:
    * `compliance_status` = `"NO_DATA"`
    * `response_text` = `"Không tìm thấy thông tin kỹ thuật tham chiếu cho dòng sản phẩm '[req_models]'. Vui lòng bổ sung tài liệu."` (hoặc `"Không có thông tin dòng sản phẩm tham chiếu. Vui lòng bổ sung tài liệu."` nếu trống).
    * `bid_spec` = `"—"`
    * `reference_text` = `"Không có tài liệu tham chiếu."`

### 5.2. Luồng truy vấn Hindsight theo lô (Batch Processing)
Để tối ưu hóa số lượng kết nối mạng và hiệu năng I/O cơ sở dữ liệu:
* **Bulk Ingestion**: Tác vụ Celery `process_rfp_task` sẽ lưu trữ toàn bộ các thực thể `ProjectRequirement` thô vào Database trước trong một transaction duy nhất.
* **Chia lô (Chunking)**:
  * Lấy danh sách các dòng yêu cầu chưa được phân tích phản hồi của dự án thầu từ cơ sở dữ liệu.
  * Chia danh sách này thành các lô (batch), mỗi lô chứa tối đa **10 dòng yêu cầu**.
  * Chạy song song truy vấn Hindsight recall và phân tích LLM cho 10 yêu cầu này trong mỗi lô thông qua Python `concurrent.futures.ThreadPoolExecutor(max_workers=10)`.
  * Sau khi lô hoàn thành, ghi nhận kết quả của lô xuống DB và cập nhật chỉ số dòng đã xử lý (`processed_rows`) trong một transaction chung của lô để tránh trễ ghi cơ sở dữ liệu.

### 5.3. Cải tiến luồng giao diện Wizard (Frontend)
* **Ẩn vùng kéo thả file**: Khi file đã được chọn thành công, khung kéo thả sẽ được ẩn đi. Thay thế bằng khung hiển thị thông tin tệp tin gọn gàng cùng nút "Thay đổi tệp".
* **Phân tách các khối cấu hình ở Bước 2**:
  * **Khối trên cùng (Global Block)**: Gom cấu hình Cột mô tả, cột đáp ứng và cột thông số thành một khối áp dụng chung duy nhất ở đầu Bước 2.
  * **Khối sản phẩm con (Product Blocks)**: Danh sách các khối nhỏ hiển thị sheet/table kèm theo ô chọn Hãng và ô nhập Dòng sản phẩm chi tiết cho mỗi hạng mục.
* **Nút Quay lại**: Bổ sung nút "Quay lại" ở Bước 2 để quay về Bước 1, đồng thời hỗ trợ chuyển ngược bằng cách click trực tiếp vào indicator tiêu đề bước 1.
