from sqlalchemy import create_engine, inspect
from backend.database.config import Base
from backend.database.models import Project

def test_project_has_column_mapping():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    inspector = inspect(engine)
    columns = [c["name"] for c in inspector.get_columns("projects")]
    assert "column_mapping" in columns
