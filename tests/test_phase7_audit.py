import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker, Session

from backend.database.config import Base
from backend.database.models import SystemAuditLog
from backend.services.audit_logger import log_audit_event_sync, log_audit_event_async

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

@pytest.fixture
def sync_db_session() -> Session:
    """Tạo database SQLite chạy trong bộ nhớ riêng hỗ trợ sync"""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    session = SessionClass()
    try:
        yield session
    finally:
        session.close()

@pytest.mark.asyncio
async def test_log_audit_event_async(async_db_session: AsyncSession):
    """Kiểm tra ghi log audit bất đồng bộ"""
    await log_audit_event_async(
        async_db_session,
        event_type="TEST_EVENT_ASYNC",
        severity="INFO",
        message="Test message async",
        details={"key": "val"}
    )
    result = await async_db_session.execute(
        select(SystemAuditLog).filter(SystemAuditLog.event_type == "TEST_EVENT_ASYNC")
    )
    log = result.scalars().first()
    assert log is not None
    assert log.message == "Test message async"
    assert log.details == {"key": "val"}

def test_log_audit_event_sync(sync_db_session: Session):
    """Kiểm tra ghi log audit đồng bộ"""
    log_audit_event_sync(
        sync_db_session,
        event_type="TEST_EVENT_SYNC",
        severity="WARNING",
        message="Test message sync",
        details={"key": "val_sync"}
    )
    log = sync_db_session.query(SystemAuditLog).filter(SystemAuditLog.event_type == "TEST_EVENT_SYNC").first()
    assert log is not None
    assert log.message == "Test message sync"
    assert log.details == {"key": "val_sync"}

@pytest.mark.asyncio
async def test_linear_rollback_endpoint(async_db_session: AsyncSession):
    """Kiểm tra khôi phục phiên bản đáp án tuyến tính qua API"""
    import uuid
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.database.config import get_db
    from backend.database.models import Project, ProjectRequirement, RequirementHistory

    project = Project(name="Project Rollback", customer_name="Customer Rollback")
    async_db_session.add(project)
    await async_db_session.commit()

    req_id = uuid.uuid4()
    req = ProjectRequirement(
        id=req_id,
        project_id=project.id,
        requirement_text="Yêu cầu cần khôi phục",
        compliance_status="PENDING_REVIEW",
        response_text="Nội dung hiện tại bản 2",
        current_version=2,
        row_index=1
    )
    async_db_session.add(req)

    # Tạo lịch sử phiên bản 1
    history_v1 = RequirementHistory(
        requirement_id=req_id,
        version_number=1,
        compliance_status="YES",
        response_text="Nội dung tốt bản 1",
        updated_by="System"
    )
    async_db_session.add(history_v1)
    await async_db_session.commit()

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)

    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)
    response = client.post(f"/api/requirements/{str(req_id)}/rollback", json={"version_number": 1})
    assert response.status_code == 200

    # Refresh kiểm chứng bản ghi chính đã lên version 3 (tuyến tính)
    await async_db_session.refresh(req)
    assert req.current_version == 3
    assert req.compliance_status == "YES"
    assert req.response_text == "Nội dung tốt bản 1"

    # Kiểm chứng lịch sử đã ghi nhận bản cũ (phiên bản 2)
    result = await async_db_session.execute(
        select(RequirementHistory)
        .filter(RequirementHistory.requirement_id == req_id)
        .order_by(RequirementHistory.version_number.desc())
    )
    histories = result.scalars().all()
    assert len(histories) == 2
    assert any(h.version_number == 2 for h in histories)

