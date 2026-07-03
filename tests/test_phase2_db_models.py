import os
import pytest
from sqlalchemy import create_engine
from dotenv import load_dotenv

load_dotenv()

def test_database_connection_and_table_creation():
    db_url = os.getenv("DATABASE_URL")
    assert db_url is not None
    
    # Tạo engine đồng bộ phục vụ test
    engine = create_engine(db_url)
    
    # Thử import models
    from backend.database.models import Base
    
    # Tạo bảng test
    Base.metadata.create_all(bind=engine)
    
    # Kiểm tra các bảng đã tồn tại trong DB
    from sqlalchemy import inspect
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    
    expected_tables = [
        "projects", "project_requirements", "requirement_history",
        "vendor_documents", "requirement_references", "llamaparse_keys",
        "system_audit_logs"
    ]
    for table in expected_tables:
        assert table in tables, f"Table {table} was not created!"
