import pytest
import hashlib
from unittest.mock import MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from backend.database.config import Base
from backend.database.models import VendorDocument, LlamaParseKey
from backend.services.vendor_ingestor import VendorDocumentIngestor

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

def test_ingestion_duplicate_check_and_parsing(db_session: Session):
    """Test chu trình nạp tài liệu: kiểm tra trùng lặp, upload MinIO, nạp Hindsight, lưu DB"""
    # 1. Setup Mock
    mock_storage = MagicMock()
    mock_hindsight = MagicMock()
    mock_hindsight.upload_document.return_value = "hindsight_doc_abc123"

    # Giả lập nội dung tệp tin Word (.docx) nhị phân
    from docx import Document
    import io
    doc = Document()
    doc.add_paragraph("Dummy content for Cisco Catalyst switch specification.")
    file_stream = io.BytesIO()
    doc.save(file_stream)
    file_data = file_stream.getvalue()
    
    file_hash = hashlib.sha256(file_data).hexdigest()

    # 2. Khởi tạo khóa LlamaParse trong DB
    key = LlamaParseKey(api_key="valid_llamaparse_key_xyz", status="ACTIVE", error_count=0)
    db_session.add(key)
    db_session.commit()

    ingestor = VendorDocumentIngestor(
        db=db_session,
        storage_client=mock_storage,
        hindsight_client=mock_hindsight
    )

    # Mock hàm gọi LlamaParse API thực tế để tránh tốn API key trong unit tests
    ingestor._call_llamaparse_api = MagicMock(return_value="# Rendered markdown text content")

    # 3. NẠP LẦN ĐẦU (Ingest New Document)
    doc_id = ingestor.ingest_document(
        vendor_name="Cisco",
        document_name="Cisco_Catalyst_Spec.docx",
        file_data=file_data
    )
    assert doc_id is not None
    
    # Kiểm tra bản ghi đã lưu trong DB
    db_doc = db_session.query(VendorDocument).filter(VendorDocument.file_hash == file_hash).first()
    assert db_doc is not None
    assert db_doc.id == doc_id
    assert db_doc.hindsight_doc_id == "hindsight_doc_abc123"
    assert db_doc.content_hash == hashlib.sha256(b"# Rendered markdown text content").hexdigest()
    assert db_doc.vendor_name == "Cisco"
    assert db_doc.minio_path == f"vendor-docs/Cisco/{file_hash}.docx"

    # Kiểm tra gọi các Mock client
    mock_storage.upload_file.assert_called_once_with(
        "vendor-docs",
        f"Cisco/{file_hash}.docx",
        file_data,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    ingestor._call_llamaparse_api.assert_called_once()
    mock_hindsight.upload_document.assert_called_once()

    # 4. NẠP TRÙNG LẶP (Ingest Duplicate Document)
    # Reset các mock
    mock_storage.upload_file.reset_mock()
    mock_hindsight.upload_document.reset_mock()
    ingestor._call_llamaparse_api.reset_mock()

    dup_doc_id = ingestor.ingest_document(
        vendor_name="Cisco",
        document_name="Cisco_Catalyst_Spec_Duplicate.docx",
        file_data=file_data
    )
    
    # Phải trả về ID của tài liệu đã tồn tại
    assert dup_doc_id == doc_id
    
    # Đảm bảo không gọi upload hay parse lần thứ hai
    mock_storage.upload_file.assert_not_called()
    ingestor._call_llamaparse_api.assert_not_called()
    mock_hindsight.upload_document.assert_not_called()

def test_llamaparse_api_page_joining(db_session: Session):
    """Test that _call_llamaparse_api joins pages with horizontal rules"""
    from unittest.mock import patch, MagicMock
    import json

    mock_storage = MagicMock()
    mock_hindsight = MagicMock()
    ingestor = VendorDocumentIngestor(
        db=db_session,
        storage_client=mock_storage,
        hindsight_client=mock_hindsight
    )

    # Simulating 3 urlopen responses sequentially
    # Response 1: upload -> returns file id
    resp_upload = MagicMock()
    resp_upload.read.return_value = json.dumps({"id": "file_123"}).encode("utf-8")
    resp_upload.__enter__.return_value = resp_upload
    
    # Response 2: parse -> returns job id
    resp_parse = MagicMock()
    resp_parse.read.return_value = json.dumps({"id": "job_123"}).encode("utf-8")
    resp_parse.__enter__.return_value = resp_parse
    
    # Response 3: status -> returns markdown with pages
    resp_status = MagicMock()
    resp_status.status = 200
    resp_status.read.return_value = json.dumps({
        "job": {"status": "COMPLETED"},
        "markdown": {
            "pages": [
                {"markdown": "Page 1 Content"},
                {"markdown": "Page 2 Content"}
            ]
        }
    }).encode("utf-8")
    resp_status.__enter__.return_value = resp_status

    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.side_effect = [resp_upload, resp_parse, resp_status]
        
        result = ingestor._call_llamaparse_api(b"dummy pdf bytes", "test.pdf", "mock_key")
        
        # Verify page separator \n\n---\n\n is used
        assert result == "Page 1 Content\n\n---\n\nPage 2 Content"
