import pytest
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from backend.database.config import Base
from backend.database.models import Project, ProjectRequirement, VendorDocument, RequirementReference
from backend.services.ai_responder import AIResponder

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

def test_generate_compliance_response_with_citations(db_session: Session):
    """Test dịch vụ AI responder: gọi Hindsight Recall, phân loại kết quả và ghi trích dẫn"""
    # 1. Setup mock hindsight client
    mock_hindsight = MagicMock()
    mock_hindsight.base_url = "http://localhost:8000"
    mock_hindsight.api_key = "mock_api_key"

    # Tạo sẵn project mẫu để lấy project_id
    project = Project(
        name="Switch Ingestion Project",
        customer_name="Customer Alpha"
    )
    db_session.add(project)
    db_session.commit()

    # Tạo sẵn tài liệu hãng trong DB
    vendor_doc = VendorDocument(
        vendor_name="Cisco",
        document_name="Cisco_Spec_Switch.docx",
        minio_path="vendor-docs/Cisco/12345.docx",
        hindsight_doc_id="cisco_hindsight_doc_123",
        file_hash="12345"
    )
    db_session.add(vendor_doc)
    
    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Thiết bị switch phải hỗ trợ PoE+ tối thiểu 30W mỗi port.",
        row_index=1
    )
    db_session.add(req)
    db_session.commit()

    responder = AIResponder(db=db_session, hindsight_client=mock_hindsight)
    
    # Giả lập Hindsight trả về tài liệu khớp
    mock_recall_results = {
        "results": [
            {
                "text": "Cisco Catalyst 9300 supports PoE+ up to 30W on all ports.",
                "document_id": "cisco_hindsight_doc_123",
                "metadata": {"vendor_name": "Cisco"}
            }
        ]
    }

    # Vá (patch) hàm gọi Hindsight thực tế và chặn LLM thực tế
    with patch.object(responder, "_call_hindsight_recall", return_value=mock_recall_results), \
         patch.object(responder, "_call_llm_completion", return_value=None):
        responder.respond_to_requirement(str(req.id), vendor_name="Cisco")

    # Kiểm chứng kết quả đáp ứng thầu
    db_session.refresh(req)
    assert req.compliance_status == "YES"
    assert "Cisco Catalyst 9300 supports PoE+" in req.response_text
    
    # Kiểm tra trích dẫn nguồn được lưu
    refs = db_session.query(RequirementReference).filter(RequirementReference.requirement_id == req.id).all()
    assert len(refs) == 1
    assert refs[0].vendor_document_id == vendor_doc.id


def test_respond_to_requirement_missing_category_models(db_session: Session):
    """Test AIResponder: khi hạng mục không cấu hình model, trả về ngay lập tức trạng thái NO_DATA"""
    mock_hindsight = MagicMock()
    project = Project(
        name="Test Project",
        customer_name="Customer Alpha",
        target_vendor="Cisco",
        column_mapping={
            "sheet_Sheet1": {
                "req_col": 0,
                "status_col": 1,
                "resp_col": 2,
                "skip": False,
                "vendor": "Cisco",
                "models": ""  # EMPTY models!
            }
        }
    )
    db_session.add(project)
    db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Yêu cầu thiết bị hỗ trợ PoE+",
        sheet_name="Sheet1",
        row_index=1
    )
    db_session.add(req)
    db_session.commit()

    responder = AIResponder(db=db_session, hindsight_client=mock_hindsight)
    responder.respond_to_requirement(str(req.id), vendor_name="Cisco")

    db_session.refresh(req)
    assert req.compliance_status == "NO_DATA"
    assert "Không có thông tin dòng sản phẩm tham chiếu" in req.response_text
    assert req.bid_spec == "-"
    assert req.reference_text is None


def test_respond_to_requirement_no_hindsight_match_for_models(db_session: Session):
    """Test AIResponder: khi không tìm thấy tài liệu nào từ Hindsight khớp với model đã chọn"""
    mock_hindsight = MagicMock()
    project = Project(
        name="Test Project",
        customer_name="Customer Alpha",
        target_vendor="Cisco",
        column_mapping={
            "sheet_Sheet1": {
                "req_col": 0,
                "status_col": 1,
                "resp_col": 2,
                "skip": False,
                "vendor": "Cisco",
                "models": "Catalyst 9300"
            }
        }
    )
    db_session.add(project)
    db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Yêu cầu thiết bị hỗ trợ PoE+",
        sheet_name="Sheet1",
        row_index=1
    )
    db_session.add(req)
    db_session.commit()

    responder = AIResponder(db=db_session, hindsight_client=mock_hindsight)

    # Giả lập Hindsight trả về kết quả cho Cisco, nhưng không cái nào khớp với Catalyst 9300
    mock_recall_results = {
        "results": [
            {
                "text": "ISR 4331 router has 3 GE ports.",
                "document_id": "cisco_isr4331_spec",
                "metadata": {"vendor_name": "Cisco"}
            }
        ]
    }

    with patch.object(responder, "_call_hindsight_recall", return_value=mock_recall_results):
        responder.respond_to_requirement(str(req.id), vendor_name="Cisco")

    db_session.refresh(req)
    assert req.compliance_status == "NO_DATA"
    assert "Không tìm thấy thông tin kỹ thuật tham chiếu cho dòng sản phẩm 'Catalyst 9300'" in req.response_text
    assert req.bid_spec == "-"
    assert req.reference_text is None


def test_respond_to_requirement_query_merging(db_session: Session):
    """Test AIResponder: query gửi đi Hindsight phải gộp cả requirement_text và requirement_spec"""
    mock_hindsight = MagicMock()
    project = Project(
        name="Test Query Merge",
        customer_name="Customer Alpha"
    )
    db_session.add(project)
    db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Thiết bị Switch Layer 3",
        requirement_spec="Hỗ trợ tối thiểu 24 cổng 10/100/1000Mbps POE+",
        row_index=1
    )
    db_session.add(req)
    db_session.commit()

    responder = AIResponder(db=db_session, hindsight_client=mock_hindsight)

    # Giả lập Hindsight trả về kết quả
    mock_recall_results = {
        "results": [
            {
                "text": "Catalyst 9300 has 24 PoE+ ports.",
                "document_id": "cisco_cat9300_spec",
                "metadata": {"vendor_name": "Cisco"}
            }
        ]
    }

    with patch.object(responder, "_call_hindsight_recall", return_value=mock_recall_results) as mock_recall:
        responder.respond_to_requirement(str(req.id), vendor_name="Cisco")
        
        # Kiểm chứng query truyền vào _call_hindsight_recall chứa cả 2 cột gộp lại
        mock_recall.assert_any_call("Thiết bị Switch Layer 3 - Hỗ trợ tối thiểu 24 cổng 10/100/1000Mbps POE+", "vendor-cisco")


def test_respond_to_requirement_llm_refinement(db_session: Session):
    """Test AIResponder: gọi LLM tinh chỉnh kết quả đáp ứng thầu thô và lưu thông số đáp ứng thầu"""
    mock_hindsight = MagicMock()
    project = Project(
        name="Test LLM Refine Project",
        customer_name="Customer Alpha"
    )
    db_session.add(project)
    db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Công suất tối đa",
        requirement_spec=">12kW",
        row_index=1
    )
    db_session.add(req)
    db_session.commit()

    responder = AIResponder(db=db_session, hindsight_client=mock_hindsight)

    # Giả lập Hindsight trả về kết quả tài liệu hãng nói về công suất 12.4kW
    mock_recall_results = {
        "results": [
            {
                "text": "The power supply maximum capacity is 12.4kW.",
                "document_id": "cisco_doc",
                "metadata": {"vendor_name": "Cisco"}
            }
        ]
    }

    # Giả lập kết quả trả về từ cổng LLM
    mock_llm_result = {
        "compliance_status": "YES",
        "refined_bid_spec": "12.4kW",
        "response_text": "Thiết bị hỗ trợ công suất tối đa 12.4kW, đáp ứng yêu cầu >12kW."
    }

    with patch.object(responder, "_call_hindsight_recall", return_value=mock_recall_results), \
         patch.object(responder, "_call_llm_completion", return_value=mock_llm_result) as mock_llm:
        responder.respond_to_requirement(str(req.id), vendor_name="Cisco")
        
        # Đảm bảo đã gọi LLM với thông số trích xuất
        mock_llm.assert_called_once()
        
    db_session.refresh(req)
    assert req.compliance_status == "YES"
    assert req.bid_spec == "12.4kW"
    assert "12.4kW" in req.response_text


def test_respond_to_requirement_with_llm_proven_heading(db_session: Session):
    """Verify that AIResponder extracts and cleans proven_heading returned by LLM"""
    mock_hindsight = MagicMock()
    project = Project(
        name="Test Heading Project",
        customer_name="Customer Omega",
        target_vendor="Cisco",
        column_mapping={}
    )
    db_session.add(project)
    db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Yêu cầu hệ thống hỗ trợ Modbus TCP",
        sheet_name="Sheet1",
        row_index=1
    )
    db_session.add(req)
    db_session.commit()

    responder = AIResponder(db=db_session, hindsight_client=mock_hindsight)

    mock_recall_results = {
        "results": [
            {
                "text": "Catalyst supports Modbus TCP protocol.",
                "document_id": "cisco_cat9300_spec_page_2",
                "metadata": {"vendor_name": "Cisco", "page": "2", "heading": "Old Heading"}
            }
        ]
    }

    mock_llm_response = {
        "compliance_status": "YES",
        "refined_bid_spec": "Modbus TCP",
        "response_text": "Hỗ trợ Modbus TCP đầy đủ.",
        "source_chunk_index": 0,
        "proven_heading": "### 4.2.3 Modbus TCP Protocol Specs"
    }

    with patch.object(responder, "_call_hindsight_recall", return_value=mock_recall_results), \
         patch.object(responder, "_call_llm_completion", return_value=mock_llm_response):
        responder.respond_to_requirement(str(req.id), vendor_name="Cisco")

    db_session.refresh(req)
    assert req.compliance_status == "YES"
    # Heading should be cleaned (### removed) and matched
    assert req.reference_text == 'Tham chiếu tài liệu "cisco_cat9300_spec" trang 2 mục 4.2.3 Modbus TCP Protocol Specs'


def test_respond_to_requirement_parallel_banks_recall(db_session: Session):
    """Verify that AIResponder queries multiple banks concurrently and merges results"""
    mock_hindsight = MagicMock()
    project = Project(
        name="Test Parallel Project",
        customer_name="Customer Delta",
        target_vendor="Cisco",
        column_mapping={}
    )
    db_session.add(project)
    db_session.commit()

    req = ProjectRequirement(
        project_id=project.id,
        requirement_text="Yêu cầu thiết bị hỗ trợ PoE+",
        sheet_name="Sheet1",
        row_index=1
    )
    db_session.add(req)
    db_session.commit()

    responder = AIResponder(db=db_session, hindsight_client=mock_hindsight)

    # Giả lập trả về từ recall cho các bank khác nhau
    mock_recall_results = {
        "results": [
            {
                "text": "Supports PoE+ on all ports.",
                "document_id": "cisco_cat9300_spec_page_3",
                "metadata": {"vendor_name": "Cisco", "page": "3", "heading": "PoE Specifications"}
            }
        ]
    }

    with patch.object(responder, "_call_hindsight_recall", return_value=mock_recall_results), \
         patch.object(responder, "_call_llm_completion", return_value=None):
        responder.respond_to_requirement(str(req.id), vendor_name="Cisco")

    db_session.refresh(req)
    assert req.compliance_status == "YES"
    assert "PoE Specifications" in req.reference_text


def test_prompt_snippets_contain_metadata_tags(db_session: Session):
    """Verify that the generated prompt contains structured metadata tags for the LLM"""
    mock_hindsight = MagicMock()
    responder = AIResponder(db=db_session, hindsight_client=mock_hindsight)

    # 1. Setup mock results with metadata
    results = [
        {
            "text": "Catalyst 9300 specs",
            "document_id": "cisco_9300_page_3",
            "metadata": {"page": "3", "heading": "4.2 PoE Configuration"}
        }
    ]

    # Call private method to compile prompts if any, or mock LLM call to capture parameters
    with patch.object(responder, "_call_llm_completion", return_value={"compliance_status": "YES"}) as mock_llm:
        # Trigger respond
        project = Project(name="Test", customer_name="Customer")
        db_session.add(project)
        db_session.commit()
        req = ProjectRequirement(project_id=project.id, requirement_text="PoE", row_index=1)
        db_session.add(req)
        db_session.commit()
        
        with patch.object(responder, "_call_hindsight_recall", return_value={"results": results}):
            responder.respond_to_requirement(str(req.id), vendor_name="Cisco")
        
        # Verify the captured prompt contains metadata tags
        assert mock_llm.called
        called_args = mock_llm.call_args[0]
        captured_prompt = called_args[1]  # user_prompt is the second positional argument
        assert "[Nguồn: cisco_9300 | Trang: 3 | Đề mục: 4.2 PoE Configuration]" in captured_prompt


def test_reference_extraction_uses_chunk_metadata_heading(db_session: Session):
    """Verify backend falls back to chunk metadata heading if LLM returns Overview or empty"""
    mock_hindsight = MagicMock()
    responder = AIResponder(db=db_session, hindsight_client=mock_hindsight)

    vendor_doc = VendorDocument(
        vendor_name="Cisco",
        document_name="Cisco_Spec.docx",
        minio_path="vendor-docs/Cisco/spec.docx",
        hindsight_doc_id="cisco_spec",
        file_hash="54321"
    )
    db_session.add(vendor_doc)
    
    project = Project(name="Test", customer_name="Customer")
    db_session.add(project)
    db_session.commit()
    req = ProjectRequirement(project_id=project.id, requirement_text="PoE", row_index=1)
    db_session.add(req)
    db_session.commit()

    results = [
        {
            "text": "PoE details here",
            "document_id": "cisco_spec_page_4",
            "metadata": {"page": "4", "heading": "4.2 PoE Config"}
        }
    ]

    llm_resp = {
        "compliance_status": "YES",
        "refined_bid_spec": "30W PoE+",
        "response_text": "Hỗ trợ PoE 30W",
        "source_chunk_index": 0,
        "proven_heading": "Tổng quan"  # Overview returned by LLM should fall back to metadata heading
    }

    with patch.object(responder, "_call_hindsight_recall", return_value={"results": results}), \
         patch.object(responder, "_call_llm_completion", return_value=llm_resp):
        responder.respond_to_requirement(str(req.id), vendor_name="Cisco")

    db_session.refresh(req)
    assert req.compliance_status == "YES"
    # Heading should be extracted from metadata since LLM returned "Tổng quan"
    assert "mục 4.2 PoE Config" in req.reference_text
    assert "trang 4" in req.reference_text


def test_reference_extraction_uses_llm_proven_heading(db_session: Session):
    """Verify backend prefers LLM heading if it is a specific subheading"""
    mock_hindsight = MagicMock()
    responder = AIResponder(db=db_session, hindsight_client=mock_hindsight)

    vendor_doc = VendorDocument(
        vendor_name="Cisco",
        document_name="Cisco_Spec.docx",
        minio_path="vendor-docs/Cisco/spec.docx",
        hindsight_doc_id="cisco_spec",
        file_hash="54321"
    )
    db_session.add(vendor_doc)
    
    project = Project(name="Test", customer_name="Customer")
    db_session.add(project)
    db_session.commit()
    req = ProjectRequirement(project_id=project.id, requirement_text="PoE", row_index=1)
    db_session.add(req)
    db_session.commit()

    results = [
        {
            "text": "PoE details here",
            "document_id": "cisco_spec_page_4",
            "metadata": {"page": "4", "heading": "4.2 PoE Config"}
        }
    ]

    llm_resp = {
        "compliance_status": "YES",
        "refined_bid_spec": "30W PoE+",
        "response_text": "Hỗ trợ PoE 30W",
        "source_chunk_index": 0,
        "proven_heading": "### 4.2.1 SFP PoE Ports"  # LLM returned detailed heading
    }

    with patch.object(responder, "_call_hindsight_recall", return_value={"results": results}), \
         patch.object(responder, "_call_llm_completion", return_value=llm_resp):
        responder.respond_to_requirement(str(req.id), vendor_name="Cisco")

    db_session.refresh(req)
    # Heading should use the LLM's detailed proven heading without '#' symbols
    assert "mục 4.2.1 SFP PoE Ports" in req.reference_text







