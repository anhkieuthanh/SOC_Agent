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
