from sqlalchemy import create_engine, inspect
from backend.database.config import Base
from backend.database.models import VendorDocument

def test_vendor_document_has_content_hash():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    inspector = inspect(engine)
    columns = [c["name"] for c in inspector.get_columns("vendor_documents")]
    assert "content_hash" in columns
