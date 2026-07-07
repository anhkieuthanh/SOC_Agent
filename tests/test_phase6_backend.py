import pytest
import pytest_asyncio
import uuid
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from backend.database.config import Base, get_db
from backend.database.models import Project, ProjectRequirement, RequirementHistory
from unittest.mock import patch, MagicMock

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
async def test_project_crud_endpoints(async_db_session: AsyncSession):
    """Kiểm thử CRUD Project APIs"""
    # 1. Tạo project mẫu
    project = Project(
        name="Project A",
        customer_name="Customer A",
        status="COMPLETED"
    )
    async_db_session.add(project)
    await async_db_session.commit()

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)

    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    # Test GET list
    response = client.get("/api/projects")
    assert response.status_code == 200
    data = response.json()
    assert len(data) >= 1
    assert any(p["name"] == "Project A" for p in data)

    # Test GET details
    response = client.get(f"/api/projects/{str(project.id)}")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Project A"
    assert data["customer_name"] == "Customer A"

@pytest.mark.asyncio
async def test_approve_and_reject_flow(async_db_session: AsyncSession):
    """Kiểm thử flow phê duyệt và từ chối đổi phiên bản"""
    # 1. Tạo project và requirement mẫu
    project = Project(name="Project Test", customer_name="Customer Test")
    async_db_session.add(project)
    await async_db_session.commit()

    req_uuid = uuid.uuid4()
    req = ProjectRequirement(
        id=req_uuid,
        project_id=project.id,
        requirement_text="Yêu cầu 1",
        compliance_status="PENDING_REVIEW",
        response_text="Câu trả lời mới đang chờ duyệt",
        current_version=2,
        row_index=1
    )
    async_db_session.add(req)
    
    # Tạo lịch sử phiên bản trước đó (đáp án cũ để phục vụ rollback)
    history = RequirementHistory(
        requirement_id=req_uuid,
        version_number=1,
        compliance_status="YES",
        response_text="Câu trả lời cũ phiên bản 1",
        updated_by="System"
    )
    async_db_session.add(history)
    await async_db_session.commit()

    # 2. Khởi tạo app
    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)
    
    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    # 3. Test APPROVE: Chuyển trạng thái PENDING_REVIEW thành APPROVED
    response = client.post(f"/api/requirements/{str(req.id)}/approve")
    assert response.status_code == 200
    
    # Reload để kiểm chứng
    await async_db_session.refresh(req)
    assert req.approval_status == "APPROVED"

    # Khôi phục trạng thái lại PENDING để test REJECT
    req.approval_status = "PENDING"
    await async_db_session.commit()

    # 4. Test REJECT: Rollback trạng thái về phiên bản 1 trong history
    response = client.post(f"/api/requirements/{str(req.id)}/reject")
    assert response.status_code == 200
    
    await async_db_session.refresh(req)
    assert req.compliance_status == "YES"
    assert req.approval_status == "PENDING"
    assert req.response_text == "Câu trả lời cũ phiên bản 1"

@pytest.mark.asyncio
async def test_chatbot_interactive_flow(async_db_session: AsyncSession):
    """Kiểm thử chatbot tương tác sửa đổi yêu cầu"""
    # 1. Tạo project và requirement
    project = Project(name="Project Chat", customer_name="Customer Chat")
    async_db_session.add(project)
    await async_db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Hệ thống hỗ trợ SSO bằng Azure AD",
        compliance_status="YES",
        response_text="Có hỗ trợ tích hợp SSO",
        current_version=1,
        row_index=1
    )
    async_db_session.add(req)
    await async_db_session.commit()

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)
    
    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    # Gửi lệnh chat sửa dòng 1
    response = client.post(
        f"/api/projects/{str(project.id)}/chat",
        json={"message": "Sửa dòng 1 thành NO - Không hỗ trợ SSO tại thời điểm hiện tại"}
    )
    assert response.status_code == 200
    chat_data = response.json()
    assert "success" in chat_data
    assert chat_data["success"] is True

    # Kiểm tra database đã tạo history và cập nhật requirement sang PENDING và NO
    await async_db_session.refresh(req)
    assert req.compliance_status == "NO"
    assert req.approval_status == "PENDING"
    assert req.response_text == "Không hỗ trợ SSO tại thời điểm hiện tại"
    assert req.current_version == 2

    # Kiểm tra đã có history cũ
    from sqlalchemy import select
    result = await async_db_session.execute(
        select(RequirementHistory).filter(RequirementHistory.requirement_id == req.id)
    )
    histories = result.scalars().all()
    assert len(histories) == 1
    assert histories[0].compliance_status == "YES"
    assert histories[0].response_text == "Có hỗ trợ tích hợp SSO"

@pytest.mark.asyncio
@patch("backend.api.projects.SyncSessionLocal")
@patch("backend.api.projects.MinIOStorage")
@patch("backend.api.projects.InPlaceOverwriter")
async def test_finalize_project(mock_overwriter_class, mock_storage_class, mock_sync_session, async_db_session: AsyncSession):
    """Kiểm thử endpoint finalize dự án để xuất file kết quả"""
    mock_overwriter_instance = MagicMock()
    mock_overwriter_class.return_value = mock_overwriter_instance
    
    mock_db = MagicMock()
    mock_sync_session.return_value = mock_db
    
    mock_sync_project = MagicMock()
    mock_sync_project.created_at = None
    mock_sync_project.result_file_minio_path = "rfp-results/projects/test-id/result/test_response.xlsx"
    
    def mock_query(model):
        q = MagicMock()
        if model == Project:
            q.filter.return_value.first.return_value = mock_sync_project
        else:
            q.join.return_value.filter.return_value.all.return_value = []
            q.filter.return_value.all.return_value = []
        return q
    mock_db.query.side_effect = mock_query

    mock_storage = MagicMock()
    mock_storage_class.return_value = mock_storage
    mock_storage.download_file.return_value = b"fake file content"

    project = Project(
        name="Project Finalize",
        customer_name="Customer Finalize",
        status="COMPLETED",
        rfp_file_minio_path="rfp-requests/test.xlsx"
    )
    async_db_session.add(project)
    await async_db_session.commit()

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)
    
    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    response = client.post(f"/api/projects/{str(project.id)}/finalize")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    
    # Check that the overwriter was called
    mock_overwriter_instance.overwrite_project_file.assert_called_once_with(str(project.id))
