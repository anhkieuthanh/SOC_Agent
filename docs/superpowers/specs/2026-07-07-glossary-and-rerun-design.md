# Đặc tả Thiết kế: Từ điển Chuyên ngành & Cơ chế Phân tích lại (Project Glossary & Rerun Analysis)

## 1. Mục tiêu
Nâng cao chất lượng và độ ổn định của việc truy vấn tài liệu kỹ thuật tiếng Anh dựa trên yêu cầu thầu tiếng Việt bằng cách:
1. Cho phép LLM dịch/tinh chỉnh câu truy vấn thầu kết hợp với **Bộ từ điển thuật ngữ kỹ thuật Việt-Anh**.
2. Xây dựng tab **"Từ điển chuyên ngành"** tích hợp trong dự án trên Frontend để người dùng duyệt và điều chỉnh bản dịch của các thuật ngữ chuyên ngành mới phát hiện.
3. Kích hoạt cơ chế **"Chạy lại phân tích (Rerun)"** áp dụng từ điển mới cập nhật để đối chiếu chính xác nhất.

---

## 2. Thiết kế Cơ sở dữ liệu (Database Schema)

Bổ sung bảng `dictionary_terms` trong [models.py](file:///Users/atif/Public/SOC_Agent/backend/database/models.py):

```python
class DictionaryTerm(Base):
    __tablename__ = "dictionary_terms"
    
    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    project_id = Column(Uuid, ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    vietnamese_term = Column(String(255), unique=True, nullable=False)
    english_translation = Column(String(255), nullable=False)
    is_approved = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
```

---

## 3. Thiết kế API Backend

Cung cấp các API router mới trong [projects.py](file:///Users/atif/Public/SOC_Agent/backend/api/projects.py):

### 3.1 Lấy danh sách từ điển của dự án
* **Method**: `GET`
* **Path**: `/api/projects/{project_id}/glossary`
* **Response**: Danh sách từ điển gồm các từ đã duyệt toàn cục (`is_approved=True`) và các từ được đề xuất riêng của dự án này (`project_id=project_id`).

### 3.2 Cập nhật bản dịch của từ khóa
* **Method**: `POST`
* **Path**: `/api/projects/{project_id}/glossary/save`
* **Payload**:
  ```json
  {
    "vietnamese_term": "công suất lạnh",
    "english_translation": "cooling capacity"
  }
  ```

### 3.3 Duyệt từ khóa
* **Method**: `POST`
* **Path**: `/api/projects/{project_id}/glossary/approve`
* **Payload**:
  ```json
  {
    "term_ids": ["uuid-1", "uuid-2"]
  }
  ```
* **Behavior**: Thiết lập `is_approved = True` và đặt `project_id = NULL`.

### 3.4 Chạy lại phân tích (Rerun)
* **Method**: `POST`
* **Path**: `/api/projects/{project_id}/rerun`
* **Behavior**:
  1. Xóa toàn bộ các `ProjectRequirement` liên quan đến `project_id` cùng các bảng con (`RequirementHistory`, `RequirementReference`).
  2. Cập nhật trạng thái dự án: `status = "PROCESSING"`, `processed_rows = 0`.
  3. Đẩy lại Celery task `process_rfp_task(project_id)` vào hàng đợi.

---

## 4. Quy trình phân tích trong Celery Task
1. Lấy toàn bộ từ khóa từ điển đã được duyệt và từ khóa đề xuất của dự án hiện tại.
2. Kiểm tra khớp chuỗi tiếng Việt thô để tìm thuật ngữ xuất hiện trong câu yêu cầu.
3. Khi dịch câu truy vấn thầu sang tiếng Anh qua LLM, đính kèm danh sách thuật ngữ và bản dịch bắt buộc để LLM tuân thủ tuyệt đối.
4. Nếu LLM phát hiện từ khóa kỹ thuật mới chưa có trong từ điển, nó tự động lưu lại vào DB dưới dạng `is_approved = False` liên kết với `project_id`.

---

## 5. Thiết kế Giao diện (Frontend UI)

### 5.1 Tab mới "Từ điển chuyên ngành"
Trong [Workspace.tsx](file:///Users/atif/Public/SOC_Agent/frontend/src/components/Workspace.tsx), thêm tab bên cạnh tab "Đáp ứng thầu". Giao diện gồm:
* Bảng hiển thị: `Thuật ngữ Việt` | `Bản dịch Anh (Input)` | `Trạng thái` | `Hành động`.
* Nút **"Lưu thay đổi"** và **"Duyệt tất cả"**.
* Nút nổi bật **"Chạy lại phân tích (Rerun)"**. Khi click, hệ thống hiện thông báo xác nhận và kích hoạt Rerun qua API, đưa người dùng trở lại tab "Đáp ứng thầu" và hiển thị thanh tiến trình đang phân tích lại từ đầu.
