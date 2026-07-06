# Batch Recall & Strict Model Reference Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement strict model reference checks in `AIResponder` (producing a direct request to supplement docs on mismatches/missing models) and refactor the backend Celery preprocessing task to run recalls concurrently in batches of 10.

**Architecture:** Update `AIResponder` to validate category-specific target models strictly (raising `NO_DATA` on mismatch) and refactor Celery `process_rfp_task` to bulk insert requirements first, then query Hindsight concurrently in chunks of 10 via a `ThreadPoolExecutor`.

**Tech Stack:** Python 3.12, FastAPI, Celery, SQLAlchemy, Pytest.

## Global Constraints
- Do not import any new external libraries unless strictly required.
- Do not modify existing API routers other than updating backend tasks/service layer dependencies.
- Ensure SQLite compatibility for tests.

---

### Task 1: Strict Model Mapping & Mismatch Evaluation in AIResponder

**Files:**
- Modify: `backend/services/ai_responder.py`
- Test: `tests/test_phase5_ai_responder.py`

**Interfaces:**
- Consumes: `ProjectRequirement` object, category config in `column_mapping`.
- Produces: Updated database attributes (`compliance_status`, `response_text`, `bid_spec`, `reference_text`) indicating `NO_DATA` when matching reference models are missing or not matched in search docs.

- [ ] **Step 1: Write failing tests in `tests/test_phase5_ai_responder.py`**
  Add test cases verifying:
  1. When no category model is configured, it immediately returns `NO_DATA` with the message "Không có thông tin dòng sản phẩm tham chiếu. Vui lòng bổ sung tài liệu."
  2. When category models are configured, but no Hindsight recall observations match any of those models, it returns `NO_DATA` with the message "Không tìm thấy thông tin kỹ thuật tham chiếu cho dòng sản phẩm '<models>'. Vui lòng bổ sung tài liệu."
  
  ```python
  def test_respond_to_requirement_missing_category_models(db_session, mock_hindsight_client):
      # Setup project with column mapping containing empty models
      # Invoke AIResponder.respond_to_requirement
      # Assert compliance_status == "NO_DATA" and response_text contains info warning
  ```

- [ ] **Step 2: Run test to verify it fails**
  Run: `PYTHONPATH=. backend/.venv/bin/python -m pytest tests/test_phase5_ai_responder.py -v`
  Expected: FAIL

- [ ] **Step 3: Implement strict model matching & evaluation in `backend/services/ai_responder.py`**
  Modify the `respond_to_requirement` method:
  1. Read the category-specific config `models` field from `column_mapping`. If `models` is empty/blank, immediately update database:
     * `compliance_status = "NO_DATA"`
     * `response_text = "Không có thông tin dòng sản phẩm tham chiếu. Vui lòng bổ sung tài liệu."`
     * `bid_spec = "—"`
     * `reference_text = "Không có tài liệu tham chiếu."`
     and return.
  2. Scan Hindsight results to match the specified models. If `best_item` remains `None` (no search results match the model keywords), update database:
     * `compliance_status = "NO_DATA"`
     * `response_text = f"Không tìm thấy thông tin kỹ thuật tham chiếu cho dòng sản phẩm '{req_models}'. Vui lòng bổ sung tài liệu."`
     * `bid_spec = "—"`
     * `reference_text = "Không có tài liệu tham chiếu."`
     and return.

- [ ] **Step 4: Run test to verify it passes**
  Run: `PYTHONPATH=. backend/.venv/bin/python -m pytest tests/test_phase5_ai_responder.py -v`
  Expected: PASS

- [ ] **Step 5: Commit**
  ```bash
  git add backend/services/ai_responder.py tests/test_phase5_ai_responder.py
  git commit -m "feat: implement strict model reference validation in AIResponder"
  ```

---

### Task 2: Batch Processing of Requirements in Celery Task

**Files:**
- Modify: `backend/worker/tasks.py`
- Test: `tests/test_phase4_celery_task.py`

**Interfaces:**
- Consumes: Celery `process_rfp_task(project_id)`.
- Produces: Concurrently parsed and responded requirements in database, updated `processed_rows` by batch size.

- [ ] **Step 1: Write failing tests in `tests/test_phase4_celery_task.py`**
  Create a test verifying that the Celery task processes all requirements in batches (chunk size 10) concurrently, commits them, and correctly updates the `processed_rows` counter of the project.

- [ ] **Step 2: Run test to verify it fails**
  Run: `PYTHONPATH=. backend/.venv/bin/python -m pytest tests/test_phase4_celery_task.py -v`
  Expected: FAIL

- [ ] **Step 3: Implement batching and concurrency in `backend/worker/tasks.py`**
  Modify the `process_rfp_task` function:
  1. In the sheet/table rows reading loops, do not call `responder.respond_to_requirement` immediately. Only instantiate `ProjectRequirement` and add them to a list.
  2. Bulk insert all requirements at the end of file parsing: `db.add_all(requirements_list)` followed by `db.commit()`.
  3. Fetch all pending requirements of the project.
  4. Slice the list into chunks of size 10.
  5. For each chunk:
     * Use `concurrent.futures.ThreadPoolExecutor(max_workers=10)` to call `responder.respond_to_requirement(str(req.id), req_vendor)` for each requirement concurrently.
     * Use a thread-safe database session or execute them and then do a final commit at the chunk boundary: `db.commit()`.
     * Update `project.processed_rows = project.processed_rows + len(chunk)` and commit.

- [ ] **Step 4: Run test to verify it passes**
  Run: `PYTHONPATH=. backend/.venv/bin/python -m pytest tests/test_phase4_celery_task.py -v`
  Expected: PASS

- [ ] **Step 5: Commit**
  ```bash
  git add backend/worker/tasks.py tests/test_phase4_celery_task.py
  git commit -m "feat: implement concurrent batch recall in Celery preprocessing task"
  ```
