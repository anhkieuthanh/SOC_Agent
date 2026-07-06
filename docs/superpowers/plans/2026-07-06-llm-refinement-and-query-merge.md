# LLM Refinement & Query Merging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Combine the "Mô tả" (`requirement_text`) and "Thông số" (`requirement_spec`) fields to query Hindsight, and call the LLM Gateway to refine the compliance status and the bid response specifications cleanly and concisely.

**Architecture:** Combine requirement fields into a single search string. Create an LLM client method in `AIResponder` using `urllib.request` that submits the combined query and retrieved context snippet, returning a structured JSON response containing compliance status, concise bid spec, and technical justification.

**Tech Stack:** Python 3.12, SQLite / PostgreSQL.

---

### Task 1: Merging Description and Technical Specifications into Hindsight Query

**Files:**
- Modify: `backend/services/ai_responder.py`
- Test: `tests/test_phase5_ai_responder.py`

**Interfaces:**
- Consumes: `ProjectRequirement` model instance.
- Produces: Concatenated query string used in `_call_hindsight_recall`.

- [ ] **Step 1: Write a failing test in `tests/test_phase5_ai_responder.py`**
  Verify that `_call_hindsight_recall` is invoked with a query string containing both `requirement_text` and `requirement_spec` separated by `" - "`.
  
  ```python
  def test_respond_to_requirement_query_merging(db_session, mock_hindsight_client):
      # Arrange: Create requirement with both requirement_text and requirement_spec
      # Act: Run respond_to_requirement
      # Assert: Verify mock_hindsight_client is called with the concatenated string
  ```

- [ ] **Step 2: Run test to verify it fails**
  Run: `PYTHONPATH=. backend/.venv/bin/python -m pytest tests/test_phase5_ai_responder.py -v`
  Expected: FAIL (or fails to match the combined query)

- [ ] **Step 3: Modify Hindsight query generation in `backend/services/ai_responder.py`**
  Modify:
  ```python
  query_text = requirement.requirement_text
  if requirement.requirement_spec:
      query_text += f" - {requirement.requirement_spec}"
  ```
  Use `query_text` inside the `_call_hindsight_recall` iteration loop.

- [ ] **Step 4: Run test to verify it passes**
  Run: `PYTHONPATH=. backend/.venv/bin/python -m pytest tests/test_phase5_ai_responder.py -v`
  Expected: PASS

- [ ] **Step 5: Commit**
  ```bash
  git add backend/services/ai_responder.py tests/test_phase5_ai_responder.py
  git commit -m "feat: concatenate description and technical specification fields in Hindsight recall query"
  ```

---

### Task 2: LLM Refinement of Compliance Status and Bid Specification

**Files:**
- Modify: `backend/services/ai_responder.py`
- Test: `tests/test_phase5_ai_responder.py`

**Interfaces:**
- Consumes: Recalled best context snippet from Hindsight, requirement details.
- Produces: LLM-refined `compliance_status` and a concise `bid_spec` matching the specification requirement.

- [ ] **Step 1: Add a unit test verifying LLM response mapping and fallback in `tests/test_phase5_ai_responder.py`**
  Add mock test cases for successful LLM response formatting (e.g. `refined_bid_spec` returns `"12.4kW"` when requirement is `">12kW"` and snippet is `"12.4kW"`).

- [ ] **Step 2: Run test to verify it fails**
  Run: `PYTHONPATH=. backend/.venv/bin/python -m pytest tests/test_phase5_ai_responder.py -v`
  Expected: FAIL

- [ ] **Step 3: Implement `_call_llm_completion` and integrate in `AIResponder`**
  1. Add `_call_llm_completion(self, system_prompt: str, user_prompt: str) -> dict` helper method:
     * Request JSON formatted output from OpenAI-compatible endpoint.
     * Handle timeouts and connection errors.
  2. Implement prompt templating:
     * Instruct the model to analyze compliance and produce a concise technical specification output for the bid response.
     * Keep the `bid_spec` value short and factual.
  3. Update `respond_to_requirement`:
     * Submit query context and retrieve response.
     * Set `requirement.compliance_status`, `requirement.bid_spec`, and `requirement.response_text` based on LLM outputs.
     * Implement robust regex/heuristics fallback if the LLM request fails.

- [ ] **Step 4: Run test to verify it passes**
  Run: `PYTHONPATH=. backend/.venv/bin/python -m pytest tests/test_phase5_ai_responder.py -v`
  Expected: PASS

- [ ] **Step 5: Commit**
  ```bash
  git add backend/services/ai_responder.py tests/test_phase5_ai_responder.py
  git commit -m "feat: integrate LLM agent refinement for compliance status and concise bid specifications"
  ```
