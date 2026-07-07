import io
import json
import pytest
import pytest_asyncio
from unittest.mock import patch, MagicMock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from backend.database.config import Base, get_db
from backend.database.models import Project, Customer


@pytest_asyncio.fixture
async def async_db_session() -> AsyncSession:
    """Tạo database SQLite chạy trong bộ nhớ riêng hỗ trợ async"""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False})
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    AsyncSessionClass = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with AsyncSessionClass() as session:
        yield session
    await engine.dispose()


@pytest.mark.asyncio
@patch("backend.api.projects.MinIOStorage")
async def test_create_project_with_temp_file_and_column_mapping(
    mock_storage_class,
    async_db_session: AsyncSession
):
    """Kiểm tra tạo dự án từ temp_file_path và column_mapping JSON"""
    mock_st = MagicMock()
    mock_storage_class.return_value = mock_st
    mock_st.download_file.return_value = b"fake file content"

    # Tạo sẵn customer trong DB
    customer = Customer(name="Test Customer", hindsight_bank_id="customer-test-customer")
    async_db_session.add(customer)
    await async_db_session.commit()
    await async_db_session.refresh(customer)

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)

    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    column_mapping = json.dumps({
        "sheet_Sheet1": {
            "req_col": 0,
            "status_col": 1,
            "resp_col": 2,
            "skip": False,
            "vendor": "Cisco",
            "models": "Catalyst 9300"
        },
        "sheet_Notes": {
            "req_col": 0,
            "status_col": 1,
            "resp_col": 2,
            "skip": True
        }
    })

    with patch("backend.worker.tasks.process_rfp_task") as mock_celery:
        mock_celery.delay = MagicMock()

        response = client.post(
            "/api/projects",
            data={
                "name": "Test Project",
                "customer_id": str(customer.id),
                "target_vendor": "Cisco",
                "temp_file_path": "rfp-requests/temp/test-uuid.xlsx",
                "column_mapping": column_mapping
            }
        )

    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Test Project"
    assert data["customer_name"] == "Test Customer"
    assert data["status"] == "PROCESSING"

    # Kiểm tra đã tải file từ MinIO temp path
    mock_st.download_file.assert_called_once_with("rfp-requests", "temp/test-uuid.xlsx")

    # Kiểm tra đã upload file lên path chính thức
    mock_st.upload_file.assert_called_once()
    upload_args = mock_st.upload_file.call_args
    assert upload_args[0][0] == "rfp-requests"  # bucket
    assert upload_args[0][1].endswith(".xlsx")  # object key ends with .xlsx

    # Kiểm tra đã xóa tệp tạm sau khi copy thành công
    mock_st.delete_file.assert_called_once_with("rfp-requests", "temp/test-uuid.xlsx")

    # Kiểm tra column_mapping được lưu đúng trong DB
    from sqlalchemy import select
    result = await async_db_session.execute(select(Project))
    project = result.scalars().first()
    assert project is not None
    assert project.column_mapping is not None
    assert project.column_mapping["sheet_Notes"]["skip"] is True


@pytest.mark.asyncio
@patch("backend.api.projects.MinIOStorage")
async def test_create_project_temp_file_not_deleted_on_copy_failure(
    mock_storage_class,
    async_db_session: AsyncSession
):
    """Kiểm tra tệp tạm KHÔNG bị xóa nếu bước copy lỗi giữa chừng"""
    mock_st = MagicMock()
    mock_storage_class.return_value = mock_st
    mock_st.download_file.return_value = b"fake file content"
    # upload_file ném lỗi -> mô phỏng copy bị lỗi
    mock_st.upload_file.side_effect = RuntimeError("MinIO upload failed")

    # Tạo sẵn customer trong DB
    customer = Customer(name="Customer Fail", hindsight_bank_id="customer-customer-fail")
    async_db_session.add(customer)
    await async_db_session.commit()
    await async_db_session.refresh(customer)

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)

    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.post(
        "/api/projects",
        data={
            "name": "Test Fail",
            "customer_id": str(customer.id),
            "target_vendor": "Juniper",
            "temp_file_path": "rfp-requests/temp/fail-uuid.xlsx",
            "column_mapping": "{}"
        }
    )

    assert response.status_code == 500

    # Kiểm tra KHÔNG xóa tệp tạm nếu copy lỗi
    mock_st.delete_file.assert_not_called()


@pytest.mark.asyncio
@patch("backend.api.projects.MinIOStorage")
async def test_create_project_invalid_column_mapping_missing_vendor_or_models(
    mock_storage_class,
    async_db_session: AsyncSession
):
    """Kiểm tra chặn tạo dự án khi column_mapping chứa hạng mục không skip nhưng trống hãng hoặc model"""
    # Tạo sẵn customer trong DB
    customer = Customer(name="Test Customer", hindsight_bank_id="customer-test-customer")
    async_db_session.add(customer)
    await async_db_session.commit()
    await async_db_session.refresh(customer)

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)

    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    # Cấu hình không hợp lệ: skip=False nhưng trống vendor
    column_mapping = json.dumps({
        "sheet_Sheet1": {
            "req_col": 0,
            "status_col": 1,
            "resp_col": 2,
            "skip": False,
            "vendor": "",
            "models": "Catalyst 9300"
        }
    })

    response = client.post(
        "/api/projects",
        data={
            "name": "Test Fail Project",
            "customer_id": str(customer.id),
            "target_vendor": "Cisco",
            "temp_file_path": "rfp-requests/temp/test-uuid.xlsx",
            "column_mapping": column_mapping
        }
    )
    assert response.status_code == 400
    assert "vendor is required" in response.json()["detail"].lower()
