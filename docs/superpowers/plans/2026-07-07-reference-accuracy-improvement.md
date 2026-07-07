# Reference Extraction Accuracy Improvement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve reference section accuracy by providing document metadata context to the LLM and implementing backend metadata resolution logic.

**Architecture:** Format each retrieved memory snippet with a metadata block containing its document name, page, and heading. Update prompt instructions so the LLM outputs correct indices and subheadings. If the LLM returns `"Tổng quan"` or is empty, resolve page/heading from the chunk's original metadata instead of overriding it.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy, pytest

## Global Constraints

* Do not add placeholders or partial code blocks. All code blocks must contain complete, copy-pasteable logic.
* Ensure all database transactions are committed and resources are cleaned up in unit tests.
* Ensure all tests pass before completing tasks.

---

### Task 1: Prompt Update & Snippet Formatting

**Files:**
* Modify: [backend/services/ai_responder.py](file:///Users/atif/Public/SOC_Agent/backend/services/ai_responder.py)
* Test: [tests/test_phase5_ai_responder.py](file:///Users/atif/Public/SOC_Agent/tests/test_phase5_ai_responder.py)

**Interfaces:**
* Consumes: Hindsight memory query response items containing `document_id`, `text`, and `metadata`.
* Produces: Formatted `snippets_text` containing block headers such as `[Nguồn: ... | Trang: ... | Đề mục: ...]`.

- [ ] **Step 1: Write the failing test**

Add a test `test_prompt_snippets_contain_metadata_tags` in [tests/test_phase5_ai_responder.py](file:///Users/atif/Public/SOC_Agent/tests/test_phase5_ai_responder.py):

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run:
```bash
PYTHONPATH=. uv run pytest tests/test_phase5_ai_responder.py -k test_prompt_snippets_contain_metadata_tags -v
```
Expected: FAIL due to missing metadata block in the compiled user prompt.

- [ ] **Step 3: Implement minimal code to format snippets and update the prompt**

Modify [backend/services/ai_responder.py:243-261](file:///Users/atif/Public/SOC_Agent/backend/services/ai_responder.py#L243-261):

```python
            # Tạo danh sách các đoạn trích dẫn để gửi cho LLM chọn lọc
            snippets_text = ""
            for idx, item in enumerate(results[:5]):
                meta = item.get("metadata", {}) or {}
                doc_id_val = item.get("document_id") or ""
                doc_name = re.sub(r'_page_\d+$', '', doc_id_val).replace(".md", "")
                page = meta.get("page", "1")
                heading = meta.get("heading", "Tổng quan")
                
                snippets_text += (
                    f"--- ĐOẠN VĂN BẢN {idx} ---\n"
                    f"[Nguồn: {doc_name} | Trang: {page} | Đề mục: {heading}]\n"
                    f"{item.get('text', '')}\n\n"
                )

            system_prompt = (
                "Bạn là một chuyên gia đối chiếu thông số kỹ thuật thầu. Hãy so sánh yều cầu kỹ thuật của hồ sơ mời thầu "
                "với các đoạn văn bản hãng trích xuất từ tài liệu để kiểm tra tính đáp ứng.\n\n"
                "Hãy trả về kết quả dưới dạng một đối tượng JSON duy nhất có định dạng sau:\n"
                "{\n"
                "  \"compliance_status\": \"YES\" | \"NO\" | \"PARTIAL\" | \"NO_DATA\",\n"
                "  \"refined_bid_spec\": \"Thông số đáp ứng thực tế của thiết bị một cách cực kỳ ngắn gọn, ví dụ: '12.4kW' hoặc '10GbE', không dài dòng giải thích.\",\n"
                "  \"response_text\": \"Giải trình ngắn gọn bằng tiếng Việt chứng minh sự đáp ứng.\",\n"
                "  \"source_chunk_index\": <chỉ số (0-based) của 'ĐOẠN VĂN BẢN' mà bạn đã dùng để lấy thông tin trả lời, ví dụ: 0 hoặc 1. Trả về null nếu không dùng đoạn nào>,\n"
                "  \"proven_heading\": \"Tiêu đề mục nhỏ nhất chứa thông tin đối chiếu này. Hãy kiểm tra nhãn '[Đề mục: ...]' tại phần đầu của ĐOẠN VĂN BẢN được chọn. Nếu văn bản trong đoạn chứa tiêu đề chi tiết hơn (như mục con có dấu #), hãy trả về tiêu đề chi tiết đó. Tuyệt đối không tự động trả về 'Tổng quan' nếu nhãn '[Đề mục: ...]' của đoạn văn bản được chọn chứa một tiêu đề cụ thể.\"\n"
                "}\n\n"
```

- [ ] **Step 4: Run test to verify it passes**

Run:
```bash
PYTHONPATH=. uv run pytest tests/test_phase5_ai_responder.py -k test_prompt_snippets_contain_metadata_tags -v
```
Expected: PASS

- [ ] **Step 5: Commit changes**

```bash
git add backend/services/ai_responder.py tests/test_phase5_ai_responder.py
git commit -m "feat: add metadata tags to LLM prompt input snippets"
```

---

### Task 2: Backend Reference Resolution & Fallback Logic

**Files:**
* Modify: [backend/services/ai_responder.py](file:///Users/atif/Public/SOC_Agent/backend/services/ai_responder.py)
* Test: [tests/test_phase5_ai_responder.py](file:///Users/atif/Public/SOC_Agent/tests/test_phase5_ai_responder.py)

**Interfaces:**
* Consumes: LLM response object containing `source_chunk_index` and `proven_heading`.
* Produces: Final resolved `best_ref_page` and `best_ref_heading` properties written to `requirement.reference_text`.

- [ ] **Step 1: Write the failing tests**

Add `test_reference_extraction_uses_chunk_metadata_heading` and `test_reference_extraction_uses_llm_proven_heading` in [tests/test_phase5_ai_responder.py](file:///Users/atif/Public/SOC_Agent/tests/test_phase5_ai_responder.py):

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run:
```bash
PYTHONPATH=. uv run pytest tests/test_phase5_ai_responder.py -k "test_reference_extraction" -v
```
Expected: FAIL as the fallback and override logic does not prioritize metadata heading when LLM returns "Tổng quan".

- [ ] **Step 3: Implement backend reference resolution logic**

Modify [backend/services/ai_responder.py:316-346](file:///Users/atif/Public/SOC_Agent/backend/services/ai_responder.py#L316-346) and [backend/services/ai_responder.py:385-409](file:///Users/atif/Public/SOC_Agent/backend/services/ai_responder.py#L385-409):

For the primary LLM path (around line 316):
```python
                if target_chunk:
                    doc_id_val = target_chunk.get("document_id")
                    if doc_id_val:
                        clean_doc_id = re.sub(r'_page_\d+$', '', doc_id_val)
                        vendor_doc = self.db.query(VendorDocument).filter(VendorDocument.hindsight_doc_id == clean_doc_id).first()
                        if vendor_doc:
                            best_ref_doc_name = vendor_doc.document_name
                            best_ref_doc_name = os.path.splitext(best_ref_doc_name)[0]
                        else:
                            best_ref_doc_name = clean_doc_id.replace(".md", "")
                    
                    # Page resolution
                    chunk_id_val = target_chunk.get("chunk_id") or ""
                    match = re.search(r'_(\d+)$', chunk_id_val)
                    if match:
                        best_ref_page = int(match.group(1)) + 1
                    
                    meta = target_chunk.get("metadata", {}) or {}
                    if meta.get("page") is not None:
                        try:
                            best_ref_page = int(meta["page"])
                        except (ValueError, TypeError):
                            best_ref_page = meta["page"]
                            
                    # Heading resolution
                    llm_heading = llm_response.get("proven_heading", "") if llm_response else ""
                    meta_heading = meta.get("heading", "Tổng quan")
                    
                    if llm_heading and llm_heading.lower().strip() != "tổng quan":
                        best_ref_heading = re.sub(r'^(#+)\s*', '', llm_heading).strip()
                    else:
                        best_ref_heading = meta_heading if meta_heading else "Tổng quan"
```

For the Fallback Heuristic path (around line 385):
```python
            if target_chunk:
                doc_id_val = target_chunk.get("document_id")
                if doc_id_val:
                    clean_doc_id = re.sub(r'_page_\d+$', '', doc_id_val)
                    vendor_doc = self.db.query(VendorDocument).filter(VendorDocument.hindsight_doc_id == clean_doc_id).first()
                    if vendor_doc:
                        best_ref_doc_name = vendor_doc.document_name
                        best_ref_doc_name = os.path.splitext(best_ref_doc_name)[0]
                    else:
                        best_ref_doc_name = clean_doc_id.replace(".md", "")
                
                chunk_id_val = target_chunk.get("chunk_id") or ""
                match = re.search(r'_(\d+)$', chunk_id_val)
                if match:
                    best_ref_page = int(match.group(1)) + 1
                
                meta = target_chunk.get("metadata", {}) or {}
                if meta.get("page") is not None:
                    try:
                        best_ref_page = int(meta["page"])
                    except (ValueError, TypeError):
                        best_ref_page = meta["page"]
                
                meta_heading = meta.get("heading", "Tổng quan")
                best_ref_heading = meta_heading if meta_heading else "Tổng quan"
```

- [ ] **Step 4: Run test to verify it passes**

Run:
```bash
PYTHONPATH=. uv run pytest tests/test_phase5_ai_responder.py -k "test_reference_extraction" -v
```
Expected: PASS

- [ ] **Step 5: Commit changes**

```bash
git add backend/services/ai_responder.py tests/test_phase5_ai_responder.py
git commit -m "feat: implement backend reference heading and page resolution logic"
```
