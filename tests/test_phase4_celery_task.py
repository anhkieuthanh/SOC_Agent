import pytest
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from backend.database.config import Base
from backend.database.models import Project, ProjectRequirement
from backend.worker.tasks import process_rfp_task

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

@patch("backend.worker.tasks.MinIOStorage")
def test_process_rfp_task_execution(mock_storage_class, db_session: Session):
    """Test chu trình chạy task Celery xử lý phân tách tệp RFP"""
    # 1. Setup mock storage và mock download tệp Word
    mock_storage = MagicMock()
    mock_storage_class.return_value = mock_storage

    from docx import Document
    import io
    doc = Document()
    doc.add_paragraph("Requirement 1: System must support SSO.")
    doc.add_paragraph("Requirement 2: Data must be encrypted at rest.")
    file_stream = io.BytesIO()
    doc.save(file_stream)
    mock_storage.download_file.return_value = file_stream.getvalue()

    # 2. Khởi tạo Project trong DB
    project = Project(
        name="RFP Project X",
        customer_name="Customer Omega",
        rfp_file_minio_path="rfp-requests/test_project.docx",
        status="PROCESSING",
        total_rows=0,
        processed_rows=0
    )
    db_session.add(project)
    db_session.commit()
    
    # Lưu lại khóa chính UUID của project khi nó còn active
    project_id = project.id
    project_id_str = str(project_id)

    # 3. Thực thi task xử lý - Vá (patch) đối tượng SyncSessionLocal trực tiếp tại module tasks
    # và mock respond_to_requirement để tránh gọi Hindsight ngoài luồng
    with patch("backend.worker.tasks.SyncSessionLocal", return_value=db_session), \
         patch("backend.services.ai_responder.AIResponder.respond_to_requirement") as mock_respond:
        process_rfp_task(project_id_str)
        assert mock_respond.call_count == 2

    # 4. Kiểm chứng DB bằng cách query lại từ đầu dùng biến cục bộ project_id
    updated_project = db_session.query(Project).filter(Project.id == project_id).first()
    assert updated_project is not None
    
    # Project status phải chuyển thành REVIEWING
    assert updated_project.status == "REVIEWING"
    assert updated_project.total_rows == 2
    assert updated_project.processed_rows == 2

    # Các yêu cầu phải được lưu tách biệt
    requirements = db_session.query(ProjectRequirement).filter(ProjectRequirement.project_id == project_id).all()
    assert len(requirements) == 2
    assert requirements[0].requirement_text == "Requirement 1: System must support SSO."
    assert requirements[0].row_index == 1
    assert requirements[1].requirement_text == "Requirement 2: Data must be encrypted at rest."
    assert requirements[1].row_index == 2
