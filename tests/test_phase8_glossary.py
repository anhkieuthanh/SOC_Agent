import pytest
import pytest_asyncio
import uuid
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy import select
from backend.database.config import Base, get_db
from backend.database.models import Project, Customer, ProjectRequirement, DictionaryTerm
from backend.api.projects import router

@pytest_asyncio.fixture
async def async_db_session() -> AsyncSession:
    """Tạo database SQLite chạy trong bộ nhớ riêng hỗ trợ async"""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    AsyncSessionClass = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False
    )
    async with AsyncSessionClass() as session:
        yield session
    await engine.dispose()

@pytest_asyncio.fixture
async def mock_db_data(async_db_session: AsyncSession):
    customer = Customer(name="Test Customer", hindsight_bank_id="customer-test-customer")
    async_db_session.add(customer)
    await async_db_session.commit()

    project = Project(
        name="Test Project",
        customer_id=customer.id,
        status="COMPLETED",
        total_rows=1,
        processed_rows=1,
        api_cost=10.0
    )
    async_db_session.add(project)
    await async_db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Yêu cầu thầu công suất lạnh của thiết bị.",
        compliance_status="YES",
        row_index=1,
        approval_status="APPROVED"
    )
    async_db_session.add(req)
    await async_db_session.commit()
    
    return project, req

def get_test_client(async_db_session: AsyncSession) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    
    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db
    
    return TestClient(app)

@pytest.mark.asyncio
async def test_get_glossary_empty(async_db_session: AsyncSession, mock_db_data):
    project, _ = mock_db_data
    client = get_test_client(async_db_session)
    
    # 1. Lấy danh sách từ điển khi chưa có gì
    response = client.get(f"/api/projects/{project.id}/glossary")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 0

@pytest.mark.asyncio
async def test_save_glossary_term(async_db_session: AsyncSession, mock_db_data):
    project, _ = mock_db_data
    client = get_test_client(async_db_session)
    
    # 2. Lưu từ khóa mới
    response = client.post(
        f"/api/projects/{project.id}/glossary/save",
        json={"vietnamese_term": "công suất lạnh", "english_translation": "cooling capacity"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["vietnamese_term"] == "công suất lạnh"
    assert data["english_translation"] == "cooling capacity"
    assert data["is_approved"] is False
    assert data["project_id"] == str(project.id)

    # 3. Lấy lại danh sách để đối soát
    response = client.get(f"/api/projects/{project.id}/glossary")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["vietnamese_term"] == "công suất lạnh"

@pytest.mark.asyncio
async def test_approve_glossary_terms(async_db_session: AsyncSession, mock_db_data):
    project, _ = mock_db_data
    client = get_test_client(async_db_session)
    
    # Tạo từ khóa đề xuất
    term = DictionaryTerm(
        project_id=project.id,
        vietnamese_term="nguồn dự phòng",
        english_translation="redundant power",
        is_approved=False
    )
    async_db_session.add(term)
    await async_db_session.commit()
    
    # 4. Phê duyệt từ khóa lên mức toàn cục
    response = client.post(
        f"/api/projects/{project.id}/glossary/approve",
        json={"term_ids": [str(term.id)]}
    )
    assert response.status_code == 200
    assert response.json() == {"success": True}
    
    # Kiểm tra trạng thái trong DB
    await async_db_session.refresh(term)
    assert term.is_approved is True
    assert term.project_id is None

@pytest.mark.asyncio
async def test_rerun_project(async_db_session: AsyncSession, mock_db_data, monkeypatch):
    project, req = mock_db_data
    client = get_test_client(async_db_session)
    
    # Mock Celery delay task
    celery_called = []
    def mock_delay(project_id_str):
        celery_called.append(project_id_str)
        
    from backend.worker import tasks
    monkeypatch.setattr(tasks.process_rfp_task, "delay", mock_delay)
    
    # 5. Kích hoạt chạy lại phân tích
    response = client.post(f"/api/projects/{project.id}/rerun")
    assert response.status_code == 200
    assert response.json() == {"success": True}
    
    # Đối soát DB: ProjectRequirement đã bị xóa
    q = select(ProjectRequirement).filter(ProjectRequirement.project_id == project.id)
    res = await async_db_session.execute(q)
    remaining = len(res.scalars().all())
    assert remaining == 0
    
    # Trạng thái project được reset
    await async_db_session.refresh(project)
    assert project.status == "PROCESSING"
    assert project.processed_rows == 0
    assert project.api_cost == 0.0
    
    # Celery được kích hoạt
    assert len(celery_called) == 1
    assert celery_called[0] == str(project.id)


@pytest.mark.asyncio
async def test_reprocess_project(async_db_session: AsyncSession, mock_db_data, monkeypatch):
    project, req = mock_db_data
    client = get_test_client(async_db_session)
    
    # Mock Celery delay task
    celery_called = []
    def mock_delay(project_id_str):
        celery_called.append(project_id_str)
        
    from backend.worker import tasks
    monkeypatch.setattr(tasks.process_rfp_task, "delay", mock_delay)
    
    # Kích hoạt reprocess
    project.rfp_file_minio_path = "test-bucket/test-rfp.xlsx"
    await async_db_session.commit()
    
    response = client.post(f"/api/projects/{project.id}/reprocess")
    assert response.status_code == 200
    
    # Đối soát DB: ProjectRequirement đã bị xóa
    q = select(ProjectRequirement).filter(ProjectRequirement.project_id == project.id)
    res = await async_db_session.execute(q)
    remaining = len(res.scalars().all())
    assert remaining == 0
    
    # Trạng thái project được reset
    await async_db_session.refresh(project)
    assert project.status == "PROCESSING"
    assert project.processed_rows == 0
    assert project.api_cost == 0.0
    assert project.result_file_minio_path is None
    assert project.zip_file_minio_path is None
    
    # Celery được kích hoạt
    assert len(celery_called) == 1
    assert celery_called[0] == str(project.id)
