import pytest
import hashlib
import uuid
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.database.config import Base
from backend.database.models import VendorDocument
from backend.worker.tasks import ingest_vendor_document_task

def test_ingest_duplicate_bypass():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        # 1. Đăng ký tệp gốc
        orig_doc = VendorDocument(
            vendor_name="TestVendor",
            document_name="original.txt",
            minio_path="bucket/orig.txt",
            hindsight_doc_id="hindsight_xyz",
            file_hash="dummy_hash_123",
            content_hash="content_hash_123",
            ingestion_status="COMPLETED"
        )
        db.add(orig_doc)
        
        # 2. Đăng ký tệp thứ hai (đang chờ)
        second_doc = VendorDocument(
            vendor_name="TestVendor",
            document_name="second.txt",
            minio_path="bucket/second.txt",
            hindsight_doc_id=None,
            file_hash="pending_hash",
            ingestion_status="PENDING"
        )
        db.add(second_doc)
        db.commit()

        # Giữ lại các ID
        second_doc_id = second_doc.id

        # Mock MinIOStorage và các client khác
        mock_storage = MagicMock()
        # file_bytes sinh ra sha256 là "dummy_hash_123"
        file_bytes = b"hello test data"
        computed_hash = hashlib.sha256(file_bytes).hexdigest()
        orig_doc.file_hash = computed_hash
        db.commit()

        mock_storage.download_file.return_value = file_bytes

        with patch("backend.worker.tasks.MinIOStorage", return_value=mock_storage), \
             patch("backend.worker.tasks.SyncSessionLocal", return_value=db), \
             patch("backend.services.hindsight_client.HindsightClient") as mock_hindsight_class:
            
            mock_hindsight = MagicMock()
            mock_hindsight_class.return_value = mock_hindsight
            
            # Chạy task
            ingest_vendor_document_task(
                document_id=str(second_doc_id),
                vendor_name="TestVendor",
                document_name="second.txt",
                minio_path="bucket/second.txt"
            )
            
            # Truy vấn lại từ DB để verify
            db.expire_all()
            doc_after = db.query(VendorDocument).filter(VendorDocument.id == second_doc_id).first()
            assert doc_after is not None
            assert doc_after.ingestion_status == "COMPLETED"
            assert doc_after.hindsight_doc_id == "hindsight_xyz"
            assert doc_after.content_hash == "content_hash_123"
            
            # Đảm bảo không gọi Hindsight upload vì bị bypass
            mock_hindsight.upload_document.assert_not_called()
            
    finally:
        db.close()
