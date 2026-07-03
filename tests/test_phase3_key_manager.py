import pytest
from datetime import datetime, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from backend.database.config import Base
from backend.database.models import LlamaParseKey
from backend.services.key_manager import LlamaParseKeyManager

@pytest.fixture
def db_session() -> Session:
    """Tạo database SQLite chạy trong bộ nhớ riêng phục vụ unit test"""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    session = SessionClass()
    try:
        yield session
    finally:
        session.close()

def test_key_rotation_best_available(db_session: Session):
    """Test lấy ra key ACTIVE có ít lỗi nhất"""
    key1 = LlamaParseKey(api_key="key_one", status="ACTIVE", error_count=1)
    key2 = LlamaParseKey(api_key="key_two", status="ACTIVE", error_count=0)
    db_session.add_all([key1, key2])
    db_session.commit()

    manager = LlamaParseKeyManager(db_session)
    active_key = manager.get_active_key()
    
    # Key ít lỗi nhất (key_two) phải được trả về trước
    assert active_key == "key_two"
    
    # Kiểm tra đã cập nhật last_used_at
    db_session.refresh(key2)
    assert key2.last_used_at is not None

def test_key_rotation_error_reporting(db_session: Session):
    """Test báo lỗi khóa làm tăng chỉ số error_count"""
    key = LlamaParseKey(api_key="key_one", status="ACTIVE", error_count=0)
    db_session.add(key)
    db_session.commit()

    manager = LlamaParseKeyManager(db_session)
    manager.report_error("key_one")
    
    db_session.refresh(key)
    assert key.error_count == 1

def test_key_rotation_exhaustion_and_recovery(db_session: Session):
    """Test đánh dấu khóa kiệt sức và kiểm tra hồi phục tự động khi hết hạn phạt"""
    now = datetime.utcnow()
    # Khóa đã kiệt sức nhưng thời gian phạt đã qua (được hồi phục)
    key1 = LlamaParseKey(
        api_key="key_one",
        status="EXHAUSTED",
        rate_limit_reset_at=now - timedelta(minutes=1),
        error_count=5
    )
    # Khóa kiệt sức chưa hết phạt (không được dùng)
    key2 = LlamaParseKey(
        api_key="key_two",
        status="EXHAUSTED",
        rate_limit_reset_at=now + timedelta(minutes=5),
        error_count=0
    )
    db_session.add_all([key1, key2])
    db_session.commit()

    manager = LlamaParseKeyManager(db_session)
    active_key = manager.get_active_key()

    # key_one phải được tự động chuyển sang ACTIVE và trả về
    assert active_key == "key_one"
    db_session.refresh(key1)
    assert key1.status == "ACTIVE"
    assert key1.rate_limit_reset_at is None

def test_key_rotation_all_exhausted(db_session: Session):
    """Test trường hợp toàn bộ các khóa đều đã bị kiệt sức và chưa hết hạn phạt"""
    now = datetime.utcnow()
    key1 = LlamaParseKey(
        api_key="key_one",
        status="EXHAUSTED",
        rate_limit_reset_at=now + timedelta(minutes=10)
    )
    db_session.add(key1)
    db_session.commit()

    manager = LlamaParseKeyManager(db_session)
    assert manager.get_active_key() is None
