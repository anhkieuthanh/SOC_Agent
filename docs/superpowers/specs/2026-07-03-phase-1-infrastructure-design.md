# Tài Liệu Thiết Kế Kỹ Thuật: Giai Đoạn 1 - Thiết Lập Hạ Tầng Docker & Môi Trường

Tài liệu này đặc tả chi tiết cấu hình hạ tầng Docker Compose chạy nội bộ và thiết lập môi trường phát triển Python Backend phục vụ hệ thống đáp ứng kỹ thuật.

---

## 1. Cấu hình Hạ tầng Docker (`docker-compose.yml`)

Hạ tầng tự host chạy hoàn toàn trên Docker bao gồm các container sau:

### Dịch vụ 1: `hindsight-db` (Cơ sở dữ liệu lưu trữ)
- **Hình ảnh (Image)**: `ankane/pgvector:v0.5.1`
- **Mục đích**: Lưu trữ dữ liệu quan hệ của FastAPI backend và hỗ trợ lưu trữ vector cho Hindsight memory.
- **Biến môi trường**: Đọc từ `.env` để bảo mật:
  - `POSTGRES_USER`: `${DB_USER}`
  - `POSTGRES_PASSWORD`: `${DB_PASSWORD}`
  - `POSTGRES_DB`: `${DB_NAME}`
- **Volume**: `hindsight_pgdata:/var/lib/postgresql/data` (đảm bảo tính bền vững dữ liệu).
- **Cổng kết nối (Ports)**: Ràng buộc vào `127.0.0.1` (`127.0.0.1:5433:5432`) để cho phép backend trên host kết nối nhưng không lộ ra mạng bên ngoài.
- **Healthcheck**: Kiểm tra trạng thái sẵn sàng kết nối của cơ sở dữ liệu mỗi 5 giây.

### Dịch vụ 2: `redis-broker` (Hàng đợi tác vụ)
- **Hình ảnh (Image)**: `redis:7-alpine`
- **Mục đích**: Broker trung chuyển message cho Celery và lưu trữ bộ nhớ đệm tạm thời.
- **Cổng kết nối (Ports)**: Ràng buộc vào `127.0.0.1` (`127.0.0.1:6379:6379`).

### Dịch vụ 3: `minio-s3` (Lưu trữ tệp thô)
- **Hình ảnh (Image)**: `minio/minio`
- **Mục đích**: Cung cấp Object Storage chuẩn S3 lưu trữ các tệp Word, Excel yêu cầu thầu gốc và các tài liệu tham chiếu hãng.
- **Lệnh chạy (Command)**: `server /data --console-address ":9001"`
- **Biến môi trường**: Đọc từ `.env` để bảo mật:
  - `MINIO_ROOT_USER`: `${MINIO_ROOT_USER}`
  - `MINIO_ROOT_PASSWORD`: `${MINIO_ROOT_PASSWORD}`
- **Volume**: `hindsight_miniodata:/data`.
- **Cổng kết nối (Ports)**:
  - `127.0.0.1:9000:9000` (API Endpoint).
  - `127.0.0.1:9001:9001` (Giao diện Web console).

### Dịch vụ 4: `hindsight-server` (Máy chủ bộ nhớ dài hạn)
- **Hình ảnh (Image)**: `ghcr.io/vectorize-io/hindsight-api:latest-slim`
- **Mục đích**: Cung cấp API server cho bộ nhớ dài hạn (Retain, Recall, Reflect).
- **Phụ thuộc**: Chỉ khởi chạy sau khi `hindsight-db` đã ở trạng thái `healthy`.
- **Cổng kết nối (Ports)**: `127.0.0.1:8000:8888`.
- **Biến môi trường**:
  - `HINDSIGHT_API_DATABASE_URL`: `postgresql://${DB_USER}:${DB_PASSWORD}@hindsight-db:5432/${DB_NAME}` (Kết nối nội bộ mạng Docker).
  - `HINDSIGHT_API_KEY`: `${HINDSIGHT_API_KEY}`
  - `HINDSIGHT_API_LLM_PROVIDER`: `openai` (Hoạt động ở chế độ tương thích OpenAI).
  - `HINDSIGHT_API_LLM_API_KEY`: Đọc từ tệp `.env`.
  - `HINDSIGHT_API_LLM_BASE_URL`: Đọc từ tệp `.env`.
  - `HINDSIGHT_API_LLM_MODEL`: Đọc từ tệp `.env`.
  - `HINDSIGHT_API_EMBEDDINGS_PROVIDER`: `openai`.
  - `HINDSIGHT_API_EMBEDDINGS_OPENAI_MODEL`: `text-embedding-3-small`.
  - `HINDSIGHT_API_RERANKER_PROVIDER`: `cohere`.
  - `HINDSIGHT_API_RERANKER_COHERE_API_KEY`: Đọc từ tệp `.env`.

### Dịch vụ 5: `celery-flower` (Giám sát hàng đợi)
- **Hình ảnh (Image)**: `mher/flower`
- **Mục đích**: Cung cấp giao diện trực quan giám sát các tác vụ Celery chạy nền.
- **Cổng kết nối (Ports)**: `127.0.0.1:5555:5555`.
- **Biến môi trường**: `CELERY_BROKER_URL=redis://redis-broker:6379/0`.

---

## 2. Thiết Kế Môi Trường Phát Triển Cục Bộ (Hybrid Developer Environment)

Ứng dụng chính (FastAPI Backend và Celery Worker) sẽ chạy trực tiếp trên máy host nhằm tối ưu hóa quá trình debug và phát triển:

### Thứ tự khởi động ứng dụng trên máy Host:
Mặc dù FastAPI và Celery chạy ngoài Docker, chúng vẫn có sự phụ thuộc khởi động nghiêm ngặt vào hạ tầng. Lập trình viên / script chạy cần tuân thủ thứ tự:
1. Khởi động các hạ tầng Docker: `docker compose up -d`.
2. Kiểm tra DB sẵn sàng (`pg_isready` trên cổng `5433`) và Redis sẵn sàng.
3. Khởi động FastAPI backend: `uv run uvicorn main:app`.
4. Khởi động Celery Worker: `uv run celery -A tasks worker`.

### Môi trường Python Backend (`uv`):
- Khởi tạo thư mục `backend/` bằng lệnh `uv init backend`.
- Tệp `pyproject.toml` sẽ bao gồm các thư viện bắt buộc sau:
  - `fastapi==0.111.0`, `uvicorn[standard]==0.30.1` (API Web Server).
  - `sqlalchemy==2.0.31`, `asyncpg==0.29.0`, `psycopg2-binary==2.9.9` (Tương tác Postgres DB).
  - `boto3==1.34.135` (Tác vụ gọi MinIO S3 API).
  - `celery==5.4.0`, `redis==5.0.7` (Quản lý hàng đợi và worker).
  - `python-docx==1.1.2`, `openpyxl==3.1.5` (Đọc/ghi tệp Excel và Word gốc).
  - `pydantic-settings==2.3.4` (Quản lý nạp biến môi trường từ tệp `.env`).
  - `pytest==8.2.2`, `pytest-asyncio==0.23.7` (Viết và thực thi kiểm thử).

### Cơ chế nạp cấu hình `.env`:
Ứng dụng Backend dùng `pydantic-settings` để đọc tệp `.env` ở thư mục gốc của dự án. File `.env` chứa các API Key thật (OpenAI, Cohere) và sẽ được thêm vào danh sách bỏ qua của Git (`.gitignore`) để đảm bảo không bị lộ thông tin bảo mật.

---

## 3. Quy Trình Xác Minh Hạ Tầng (Verification Plan)

### A. Kiểm thử Tự Động (Automated Testing)
Viết tệp kiểm thử `tests/phase1_infrastructure_test.py`:
1. Kết nối tới database PostgreSQL và kiểm thử tạo bảng ảo, kiểm tra extension `pgvector`.
2. Kiểm tra Hindsight API thông qua mã phản hồi `200 OK` từ endpoint `/health`.
3. Kiểm tra khả năng tạo và xóa bucket thử nghiệm trên local MinIO endpoint bằng `boto3`.

### B. Kiểm thử Thủ Công (Manual Verification)
1. Chạy lệnh `docker compose up -d` và đảm bảo toàn bộ container lên bình thường (`STATUS: Up (healthy)`).
2. Kiểm tra giao diện quản trị MinIO Console tại địa chỉ `http://localhost:9001` và Flower Dashboard tại `http://localhost:5555`.
3. Khởi tạo môi trường ảo và đồng bộ hóa dependencies bằng lệnh:
   ```bash
   uv sync
   ```
