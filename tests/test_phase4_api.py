import pytest
import pytest_asyncio
import uuid
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from backend.database.config import Base, get_db
from backend.database.models import Project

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

@pytest.mark.asyncio
async def test_get_project_progress_http(async_db_session: AsyncSession):
    """Test HTTP API lấy tiến trình xử lý dự án"""
    # 1. Khởi tạo dự án mẫu trong DB
    project = Project(
        name="FastAPI Progress Project",
        customer_name="Customer B",
        status="PROCESSING",
        total_rows=10,
        processed_rows=3
    )
    async_db_session.add(project)
    await async_db_session.commit()

    # 2. Khởi tạo FastAPI App và nhúng Router tiến trình
    from backend.api.progress import router
    app = FastAPI()
    app.include_router(router)

    # Ghi đè DB Dependency sử dụng test session
    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    # 3. Thực thi HTTP request kiểm tra kết quả
    client = TestClient(app)
    response = client.get(f"/api/projects/{str(project.id)}/progress")
    
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == str(project.id)
    assert data["status"] == "PROCESSING"
    assert data["total_rows"] == 10
    assert data["processed_rows"] == 3
    assert data["progress_percentage"] == 30.0

@pytest.mark.asyncio
async def test_websocket_progress(async_db_session: AsyncSession):
    """Test kết nối WebSocket đẩy tiến trình thực tế"""
    # 1. Khởi tạo dự án đã hoàn thành (để thoát vòng lặp lập tức tránh treo test)
    project = Project(
        name="WebSocket Progress Project",
        customer_name="Customer C",
        status="COMPLETED",
        total_rows=20,
        processed_rows=20
    )
    async_db_session.add(project)
    await async_db_session.commit()

    from backend.api.progress import router
    app = FastAPI()
    app.include_router(router)
    
    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)
    
    # 2. Thực hiện kết nối websocket và nhận payload json
    with client.websocket_connect(f"/ws/projects/{str(project.id)}") as websocket:
        data = websocket.receive_json()
        assert data["status"] == "COMPLETED"
        assert data["total_rows"] == 20
        assert data["processed_rows"] == 20
        assert data["progress_percentage"] == 100.0
