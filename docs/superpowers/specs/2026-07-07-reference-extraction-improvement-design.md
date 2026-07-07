# Design Specification: Reference Extraction Accuracy Improvement

**Date:** 2026-07-07  
**Topic:** Reference Extraction Accuracy Improvement

---

## 1. Goal

Currently, the reference section (page number and heading) generated for each compliance item is inaccurate, frequently defaulting to `"Tổng quan"` for all references. This issue is caused by:
1. The LLM snippets not receiving metadata context (such as the document name, page number, and heading of each retrieved chunk).
2. The backend code overriding specific metadata headings with the LLM's default `"Tổng quan"` return value.

We will build a mechanism that format-injects metadata directly into the LLM snippets, refines prompt instructions, and implements smart backend resolution to merge LLM-inferred headings with original document metadata.

---

## 2. Proposed Changes

### 2.1. Backend Services: `backend/services/ai_responder.py`

#### A. Document Snippet Serialization
Modify the text compilation loop in `respond_to_requirement` to include structured metadata at the header of each chunk:
```python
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
```

#### B. LLM Prompt Update
Update the prompt's `proven_heading` description to instruct the LLM:
* Read and utilize the `[Đề mục: ...]` metadata block if it represents the correct section.
* If a more precise subheading is written in the chunk text, return that subheading.
* Never return `"Tổng quan"` if the metadata block contains a specific heading.

#### C. Backend Reference Resolution Logic
For both the primary LLM path and the heuristic fallback path:
1. Extract the `source_chunk_index` from the LLM response.
2. Retrieve the selected chunk and its `metadata` (containing `page` and `heading`).
3. Resolve the page number:
   * Try reading `meta.get("page")`.
   * Fallback to regex parsing page number from the `document_id` (e.g. `_page_(\d+)`).
4. Resolve the heading:
   * If the LLM returned a custom `proven_heading` and it is not `"Tổng quan"` (case-insensitive), use the LLM's heading.
   * Otherwise, use `meta.get("heading")`.
   * If both are empty or `"Tổng quan"`, default to `"Tổng quan"`.

---

## 3. Verification Plan

### 3.1. Automated Unit Tests
We will add unit tests in [tests/test_phase5_ai_responder.py](file:///Users/atif/Public/SOC_Agent/tests/test_phase5_ai_responder.py):
* **`test_reference_extraction_uses_chunk_metadata_heading`**: Verifies that when the LLM returns `"Tổng quan"` but the chunk metadata has a specific heading (e.g. `"## 4.2 Cấu hình"`), the final reference resolves to the metadata heading.
* **`test_reference_extraction_uses_llm_proven_heading`**: Verifies that when the LLM returns a more specific subheading found in the text (e.g. `"### 4.2.1 Cổng SFP"`), the final reference resolves to that specific subheading.
* **`test_prompt_snippets_contain_metadata_tags`**: Verifies that the compiled prompt contains structured `[Nguồn: ... | Trang: ... | Đề mục: ...]` headers.
