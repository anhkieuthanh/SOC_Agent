import pytest
import pytest_asyncio
from unittest.mock import patch, MagicMock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker, Session

from backend.database.config import Base, get_db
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

@pytest.mark.asyncio
@patch("backend.api.vendors.MinIOStorage")
@patch("backend.api.vendors.HindsightClient")
async def test_vendor_document_delete_flow(mock_hindsight, mock_storage, async_db_session: AsyncSession):
    """Kiểm tra quy trình xóa tài liệu hãng (xóa mềm khi đang sử dụng, xóa cứng khi chưa dùng)"""
    from unittest.mock import MagicMock
    from backend.database.models import Project, ProjectRequirement, VendorDocument, RequirementReference

    mock_hs_instance = MagicMock()
    mock_hindsight.return_value = mock_hs_instance
    
    mock_st_instance = MagicMock()
    mock_storage.return_value = mock_st_instance

    # 1. Tạo VendorDocument mẫu
    doc_in_use = VendorDocument(
        vendor_name="Cisco",
        document_name="cisco_switch.pdf",
        minio_path="vendor-docs/Cisco/hash1.pdf",
        hindsight_doc_id="hs_doc_1",
        file_hash="hash1",
        is_archived=False
    )
    doc_free = VendorDocument(
        vendor_name="Juniper",
        document_name="juniper_router.pdf",
        minio_path="vendor-docs/Juniper/hash2.pdf",
        hindsight_doc_id="hs_doc_2",
        file_hash="hash2",
        is_archived=False
    )
    async_db_session.add_all([doc_in_use, doc_free])
    await async_db_session.commit()

    # Tạo tham chiếu giả để doc_in_use bị coi là đang được dùng
    proj = Project(name="Proj test ref", customer_name="Customer test ref")
    async_db_session.add(proj)
    await async_db_session.commit()
    
    req = ProjectRequirement(
        project_id=proj.id,
        requirement_text="Req test ref",
        row_index=1
    )
    async_db_session.add(req)
    await async_db_session.commit()

    ref = RequirementReference(
        requirement_id=req.id,
        vendor_document_id=doc_in_use.id
    )
    async_db_session.add(ref)
    await async_db_session.commit()

    from backend.api.vendors import router
    app = FastAPI()
    app.include_router(router)
    
    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)

    # TEST A: Xóa tài liệu đang sử dụng -> SOFT DELETE
    response = client.delete(f"/api/vendors/documents/{str(doc_in_use.id)}")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "soft_deleted"
    
    await async_db_session.refresh(doc_in_use)
    assert doc_in_use.is_archived is True
    
    # TEST B: Xóa tài liệu chưa dùng -> HARD DELETE (xóa Postgres, MinIO, Hindsight)
    response = client.delete(f"/api/vendors/documents/{str(doc_free.id)}")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "hard_deleted"

    # Kiểm tra database không còn doc_free
    check_result = await async_db_session.execute(
        select(VendorDocument).filter(VendorDocument.id == doc_free.id)
    )
    assert check_result.scalars().first() is None
    
    # Kiểm tra đã gọi s3_client và hindsight
    mock_st_instance.delete_file.assert_called_once_with("vendor-docs", "Juniper/hash2.pdf")
    assert mock_hs_instance.delete_document.call_count == 2
    mock_hs_instance.delete_document.assert_any_call("hs_doc_1", "vendor-cisco")
    mock_hs_instance.delete_document.assert_any_call("hs_doc_2", "vendor-juniper")


@pytest.mark.asyncio
@patch("backend.worker.tasks.MinIOStorage")
@patch("backend.services.hindsight_client.HindsightClient")
@patch("backend.services.vendor_ingestor.VendorDocumentIngestor")
async def test_reconciliation_self_healing(


    mock_ingestor_class,
    mock_hindsight_class,
    mock_storage_class,
    async_db_session: AsyncSession
):
    """Kiểm tra đối soát tự phục hồi (Self-Healing) khi mất vector trên Hindsight"""
    from unittest.mock import MagicMock
    from backend.database.models import VendorDocument

    mock_hs = MagicMock()
    mock_hindsight_class.return_value = mock_hs
    
    mock_st = MagicMock()
    mock_storage_class.return_value = mock_st
    mock_st.download_file.return_value = b"Fake Word Content Binary"
    
    mock_ing = MagicMock()
    mock_ingestor_class.return_value = mock_ing
    mock_ing.ingest_document.return_value = "new_hs_id"

    # Tạo VendorDocument đang active trong DB
    doc = VendorDocument(
        vendor_name="Cisco",
        document_name="cisco.docx",
        minio_path="vendor-docs/Cisco/hash123.docx",
        hindsight_doc_id="hs_doc_123",
        file_hash="hash123",
        is_archived=False
    )
    async_db_session.add(doc)
    await async_db_session.commit()

    # Giả lập Hindsight ném lỗi 404 (Không tồn tại tài liệu)
    mock_hs.get_document.side_effect = RuntimeError("Hindsight get failed with status 404: Not Found")

    # Chạy tiến trình đối soát (gọi đồng bộ)
    from backend.worker.tasks import reconcile_documents_task
    
    # Mock db session maker bên trong task để dùng async_db_session (chuyển đổi sync)
    with patch("backend.worker.tasks.SyncSessionLocal") as mock_session_maker:
        # Nhúng sync session giả lập trả về danh sách tài liệu
        mock_sync_session = MagicMock()
        mock_session_maker.return_value = mock_sync_session
        mock_sync_session.query().filter().all.return_value = [doc]
        
        # Thiết lập bản ghi nạp lại có ID mới
        new_rec = MagicMock()
        new_rec.hindsight_doc_id = "new_hs_id"
        mock_sync_session.query().filter().first.return_value = new_rec
        
        reconcile_documents_task()

        
        # Kiểm chứng đã thực hiện nạp lại tài liệu
        mock_st.download_file.assert_called_once_with("vendor-docs", "Cisco/hash123.docx")
        mock_ing.ingest_document.assert_called_once_with(
            vendor_name="Cisco",
            document_name="cisco.docx",
            file_data=b"Fake Word Content Binary"
        )

        
        # Kiểm chứng đã cập nhật hindsight_doc_id mới vào database
        assert doc.hindsight_doc_id == "new_hs_id"

@pytest.mark.asyncio
async def test_get_requirement_history(async_db_session: AsyncSession):
    """Kiểm tra API lấy danh sách lịch sử phiên bản của một yêu cầu thầu"""
    import uuid
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.database.config import get_db
    from backend.database.models import Project, ProjectRequirement, RequirementHistory

    project = Project(name="Project History Test", customer_name="Customer History Test")
    async_db_session.add(project)
    await async_db_session.commit()

    req_id = uuid.uuid4()
    req = ProjectRequirement(
        id=req_id,
        project_id=project.id,
        requirement_text="Yêu cầu cần kiểm tra lịch sử",
        compliance_status="APPROVED",
        response_text="Phản hồi hiện tại",
        current_version=3,
        row_index=1
    )
    async_db_session.add(req)

    # Thêm lịch sử bản 1
    history_v1 = RequirementHistory(
        requirement_id=req_id,
        version_number=1,
        compliance_status="YES",
        response_text="Phản hồi tốt bản 1",
        updated_by="Engineer A"
    )
    # Thêm lịch sử bản 2
    history_v2 = RequirementHistory(
        requirement_id=req_id,
        version_number=2,
        compliance_status="NO",
        response_text="Phản hồi tệ bản 2",
        updated_by="Engineer B"
    )
    async_db_session.add_all([history_v1, history_v2])
    await async_db_session.commit()

    from backend.api.projects import router
    app = FastAPI()
    app.include_router(router)

    async def override_get_db():
        yield async_db_session
    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)
    response = client.get(f"/api/requirements/{str(req_id)}/history")
    assert response.status_code == 200
    history_list = response.json()
    
    assert len(history_list) == 2
    # Phải sắp xếp giảm dần theo version_number (v2 trước, v1 sau)
    assert history_list[0]["version_number"] == 2
    assert history_list[0]["compliance_status"] == "NO"
    assert history_list[0]["updated_by"] == "Engineer B"
    
    assert history_list[1]["version_number"] == 1
    assert history_list[1]["compliance_status"] == "YES"
    assert history_list[1]["updated_by"] == "Engineer A"


@pytest.mark.asyncio
@patch("backend.worker.tasks.MinIOStorage")
@patch("backend.services.hindsight_client.HindsightClient")
@patch("backend.services.vendor_ingestor.VendorDocumentIngestor")
async def test_reconciliation_checksum_mismatch(
    mock_ingestor_class,
    mock_hindsight_class,
    mock_storage_class,
    async_db_session: AsyncSession
):
    """Kiểm tra đối soát tự phục hồi (Self-Healing) khi lệch checksum file trên MinIO hoặc Hindsight"""
    from unittest.mock import MagicMock
    from backend.database.models import VendorDocument
    import hashlib

    mock_hs = MagicMock()
    mock_hindsight_class.return_value = mock_hs
    
    mock_st = MagicMock()
    mock_storage_class.return_value = mock_st
    # file gốc tải từ MinIO sinh ra hash khác với hash123 trong DB
    new_file_data = b"New binary file data"
    new_file_hash = hashlib.sha256(new_file_data).hexdigest()
    mock_st.download_file.return_value = new_file_data
    
    mock_ing = MagicMock()
    mock_ingestor_class.return_value = mock_ing
    mock_ing.ingest_document.return_value = "healed_hs_id"

    # Tạo VendorDocument đang active trong DB với hash ban đầu
    doc = VendorDocument(
        vendor_name="Cisco",
        document_name="cisco.docx",
        minio_path="vendor-docs/Cisco/hash123.docx",
        hindsight_doc_id="hs_doc_123",
        file_hash="hash123",
        content_hash="old_content_hash",
        is_archived=False
    )
    async_db_session.add(doc)
    await async_db_session.commit()

    # Giả lập Hindsight trả về content_hash cũ nhưng file_hash lệch sẽ kích hoạt self-healing
    mock_hs.get_document.return_value = {"content_hash": "old_content_hash"}

    # Chạy tiến trình đối soát (gọi đồng bộ)
    from backend.worker.tasks import reconcile_documents_task
    
    with patch("backend.worker.tasks.SyncSessionLocal") as mock_session_maker:
        mock_sync_session = MagicMock()
        mock_session_maker.return_value = mock_sync_session
        mock_sync_session.query().filter().all.return_value = [doc]
        
        # Thiết lập bản ghi nạp lại có ID mới
        new_rec = MagicMock()
        new_rec.hindsight_doc_id = "healed_hs_id"
        new_rec.content_hash = "healed_content_hash"
        mock_sync_session.query().filter().first.return_value = new_rec
        
        reconcile_documents_task()
        
        # Kiểm chứng đã thực hiện nạp lại tài liệu
        mock_st.download_file.assert_called_once_with("vendor-docs", "Cisco/hash123.docx")
        mock_ing.ingest_document.assert_called_once_with(
            vendor_name="Cisco",
            document_name="cisco.docx",
            file_data=new_file_data
        )
        
        # Kiểm chứng đã cập nhật hindsight_doc_id mới, content_hash mới, và đặc biệt là file_hash mới vào DB
        assert doc.hindsight_doc_id == "healed_hs_id"
        assert doc.content_hash == "healed_content_hash"
        assert doc.file_hash == new_file_hash




