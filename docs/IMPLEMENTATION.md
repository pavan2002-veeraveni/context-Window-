# Implementation Guide — Context Window Manager (Topic 2)

This guide explains the exact code implementation of every backend and frontend module, including data structures, invariants, algorithms, and extension points.

---

## 1. Backend Configuration & Entrypoint

### `backend/app/config.py`
Defines an immutable `@dataclass(frozen=True)` `Settings` loaded strictly from environment variables:
- `database_url` (default: PostgreSQL localhost URL)
- `cors_origins` (parsed from comma-separated `CORS_ORIGINS`)
- `tokenizer_kind` (`auto`, `tiktoken`, or `deterministic`)
- Defaults for `context_ceiling` (`400`), `completion_reserve` (`80`), `summary_max_tokens` (`100`), `max_steps` (`250`), `timeout_s` (`5.0`), and `max_retries` (`3`).

### `backend/app/db.py`
Creates the SQLAlchemy 2 `engine`, `SessionLocal` (`autoflush=False`, `autocommit=False`, `expire_on_commit=False`), `Base` (`DeclarativeBase`), request dependency `get_db()`, and `check_db_ready()` (`SELECT 1`). Passes `connect_args={"check_same_thread": False}` only when `database_url` starts with `sqlite`.

### `backend/app/main.py`
Creates the FastAPI app, registers `CORSMiddleware`, mounts `v1_router` (`/api/v1`), and calls `Base.metadata.create_all(bind=engine)` on startup **only for SQLite URLs** (PostgreSQL deployments use Alembic migrations).

---

## 2. Core Domain Modules (`backend/app/core/`)

### 2.1 Tokenization — `tokens.py`

Abstract base class `Tokenizer` establishes a single contract across production and tests:

- `MESSAGE_OVERHEAD_TOKENS = 4` (consistent per-message role/framing overhead).
- `count_message(message)` returns `count_text(message.get("content", "")) + 4`.
- `count_messages(messages)` sums `count_message` across the sequence.

Implementations:
- **`TiktokenTokenizer` (`tiktoken:cl100k_base`):** Encodes text via `tiktoken.get_encoding("cl100k_base")`.
- **`DeterministicFakeTokenizer` (`deterministic-local-word-v1`):** Counts matches of `re.compile(r"\w+|[^\w\s]", re.UNICODE)`. Used for fast offline tests and deterministic CI runs.

Resolution via `get_tokenizer(kind)`:
- `"deterministic"` → always `DeterministicFakeTokenizer`
- `"tiktoken"` → requires `tiktoken` (`TiktokenTokenizer("cl100k_base")`)
- `"auto"` (default) → `TiktokenTokenizer` if installed, otherwise falls back to `DeterministicFakeTokenizer`.

### 2.2 Window Accounting & Sliding Eviction — `context.py`

**Hard Ceiling Invariant (defined once in `WindowAccounting`):**

```text
input_tokens         = system_tokens + summary_tokens + history_tokens
total_reserved_usage = input_tokens + completion_reserve
free_tokens          = context_ceiling - total_reserved_usage
fits                 = (total_reserved_usage <= context_ceiling)
```

**`validate_limits(context_ceiling, completion_reserve)`:**
- Raises `InvalidBudgetError` if `context_ceiling <= 0`, `completion_reserve < 0`, or `completion_reserve >= context_ceiling`.

**`build_head_messages(system, summary)`:**
- Always emits `{"role": "system", "content": system}`.
- If `summary.strip()` is non-empty, appends `{"role": "system", "content": f"Conversation so far: {summary.strip()}"}`.

**`_group_into_turns(history)`:**
- Pairs adjacent `user` + `assistant` messages into a 2-message atomic unit; standalone messages remain 1-message units.

**`fit_sliding_window(...)`:**
1. Validates limits and computes `head_tokens`.
2. Raises `ContextBudgetExceededError` if `head_tokens + completion_reserve > context_ceiling`.
3. Iterates turn units **backward** (newest → oldest).
4. Keeps contiguous newest turns while `head_tokens + running_history_tokens + unit_tokens + completion_reserve <= context_ceiling`.
5. Once any turn cannot fit (`evicting = True`), evicts that turn and all older turns so chronological continuity is never broken.
6. Emits `EvictionDecision` entries (`turn_index`, `roles`, `tokens_freed`, `reason`), recomputes `WindowAccounting`, and asserts `accounting.fits`.

### 2.3 Rolling Summarizer — `summarizer.py`

**Structured Fact Pattern (`_FACT_RE`):**
```python
re.compile(
    r"(?:FACT|DECISION|BUDGET|DEADLINE|OWNER|REGION|PROJECT|CODE|TARGET|SLA|ALERT)\s*[:=-]\s*[^.\n;]+",
    re.IGNORECASE,
)
```

**`deterministic_summarize(existing_summary, evicted_messages, summary_max_tokens, tokenizer)`:**
1. Rejects `summary_max_tokens < 10` with `InvalidBudgetError`.
2. Splits `existing_summary` on `" | "` and deduplicates entries case-insensitively.
3. For each evicted message, extracts all `_FACT_RE` matches; if none match, stores a compact snippet (`f"{role}: {first_80_chars}"`).
4. Packs **structured fact items first**, then up to the 6 most recent non-fact snippets, stopping before exceeding `summary_max_tokens`.
5. If even the first item exceeds the budget, performs hard word-level trimming (falling back to `"Summary compacted."`).

**`fit_with_rolling_summary(...)`:**
1. Runs initial `fit_sliding_window`. If `evicted_history` is empty, returns immediately without invoking the summarizer.
2. Calls `summarizer_fn` (or `deterministic_summarize`) inside `call_with_timeout_and_retry(operation="rolling_summarizer", ...)`.
3. Validates output via `validate_model_output(max_chars=summary_max_tokens * 12)`.
4. Re-enforces hard token cap `<= summary_max_tokens` by popping trailing words if a custom summarizer exceeded the budget.
5. Re-runs `fit_sliding_window` on `initial_fit.kept_history` with the updated rolling summary so the combined message list + reserve strictly fits within `context_ceiling`.
6. Returns `RollingSummaryResult` containing the final `FitResult`, previous/updated summary, `summary_tokens`, and total `evicted_count`.

### 2.4 Guardrails & Typed Errors — `guardrails.py`, `errors.py`

Base exception: `ContextWindowError` (with string `.category`):
- `InvalidBudgetError` (`"invalid_budget"`)
- `ContextBudgetExceededError` (`"budget_exceeded"`)
- `StepLimitExceededError` (`"step_limit_exceeded"`)
- `ProviderTimeoutError` (`"timeout"`)
- `TransientProviderError` (`"transient_error"`)
- `OutputValidationError` (`"output_quarantined"`)

Guardrail utilities:
- **`StepLimiter(max_steps, tracer)`:** Increments `steps` on every `.tick(operation)` call; raises `StepLimitExceededError` when `steps > max_steps`.
- **`call_with_timeout_and_retry(...)`:** Executes `fn` in a `ThreadPoolExecutor(max_workers=1)` with `future.result(timeout=timeout_s)`. Only retries `TransientProviderError` with exponential backoff `base_backoff_s * (2 ** (attempt - 1))`. Timeouts, validation errors, and budget errors fail immediately.
- **`validate_model_output(output, max_chars=20_000, tracer=None)`:** Rejects non-strings, whitespace-only strings, strings exceeding `max_chars`, null bytes (`"\x00"`), and `"[CORRUPT_OUTPUT]"`. Records `outcome="quarantined"` and raises `OutputValidationError`.

### 2.5 Structured Tracer — `tracer.py`

- `TraceEvent` fields: `timestamp_utc`, `run_id`, `operation`, `attempt`, `timeout_s`, `duration_ms`, `token_accounting`, `outcome`, `failure_category`, `metadata`.
- `redact_secrets(value)` recursively scrubs sensitive dict keys and regex-matched tokens (`api_key`, `authorization`, `bearer`, `token`, `secret`, `password`, `sk-...`, `AIza...`).
- `TraceRecorder.save_json(path)` creates parent directories and writes pretty-printed JSON.

### 2.6 Model Simulator & External Adapter — `simulator.py`

- **`local_deterministic_complete(messages)`** (`local-deterministic-simulator-v1`): Finds the latest `user` message, scans all preceding messages (`messages[:-1]`) for fact keys (`PROJECT`, `DEADLINE`, `BUDGET`, `OWNER`, `REGION`, `SLA`, `CODE`), and returns the latest matching `KEY: value` or `KEY: UNKNOWN (not present in current context window)`. For non-fact prompts, returns an acknowledgment containing the message count.
- **`call_model(messages, mode=...)`**:
  - `mode="local"` (default): Wraps `local_deterministic_complete` with timeout/retry and output validation.
  - `mode="external"`: Requires `PROVIDER_API_KEY` and `PROVIDER_API_URL`; posts OpenAI-compatible JSON payload via `httpx.post`; converts HTTP `429` and `>= 500` to `TransientProviderError` for retry; validates returned text before returning.

### 2.7 Assessment Task Runners — `tasks.py`

| Function | Description |
| --- | --- |
| `run_task1_accounting` | Runs `compute_accounting` on a seeded `PROJECT: Orion-7` turn and records trace. |
| `run_task2_sliding_window` | Generates 12 turns under tight ceiling (`220`, reserve `60`) and verifies system prompt preservation and eviction log. |
| `run_task3_rolling_summary` | Seeds 4 key facts + 10 update pairs (`ceiling=260`, `reserve=60`, `summary_max_tokens=80`) and verifies bounded memo re-injection. |
| `run_task4_overflow` | Loops `total_turns=200` with `StepLimiter(max_steps=250)`, calls `fit_with_rolling_summary` + `call_model("local")` each turn, tracks `max_observed_usage` and `overflow_errors`. |
| `run_task5_quality_delta` | Seeds 5 `RECALL_FACTS` + 18 filler pairs; evaluates both pure truncation and rolling summary across all 5 questions using exact case-insensitive substring scoring (`1.0` or `0.0`). |
| `run_guardrails_demo` | Exercises step limit, timeout firing, 3-attempt transient retry recovery, budget rejection, and output quarantine. |

---

## 3. Background Run Service (`backend/app/services/run_service.py`)

`execute_assessment_run(run_id, task, config)`:
1. Opens a fresh `SessionLocal()` session (never shares the request-scoped session).
2. Transitions `AssessmentRun.status` from `"queued"` to `"running"` and commits.
3. Dispatches to the matching function in `app/core/tasks.py`.
4. Persists `EvictionEvent` rows (when `result["eviction_log"]` is present) and flattens trace events from `result["trace"]` (or each task sub-dict when `task == "all"`) into `TraceRecord` rows.
5. Saves `result_json`, sets `status="completed"`, stamps `completed_at` (UTC), and commits.
6. On exception, rolls back, sets `status="failed"` with `error_message`, and closes the session in `finally`.

---

## 4. Frontend Implementation (`frontend/src/`)

### `api.ts`
- Resolves `API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1"`.
- Exports TypeScript interfaces: `Turn`, `Conversation`, `WindowAccounting`, `FitResponse`, `AssessmentRun`.
- Wraps `fetch` with a 15-second `AbortController` timeout and parses FastAPI `detail` strings or validation error arrays into thrown `Error` instances.
- Exposes `api.ready`, `listConversations`, `createConversation`, `updateLimits`, `appendTurn`, `fitWindow`, `startRun`, `listRuns`, `getRun`, `getRunTraces`, and `exportTraceUrl`.

### `App.tsx`
- Manages local React state for `tab`, `backendStatus`, `conversations`, `selectedConvId`, `fitResult`, `runs`, `selectedRunId`, `traceEvents`, `loading`, and `error`.
- On mount, runs `refreshAll()` calling `/ready`, `/conversations`, and `/runs` in parallel.
- Polls `GET /api/v1/runs` every `1000ms` via `useEffect` whenever any run has status `"queued"` or `"running"`.
- Reloads `GET /api/v1/runs/{id}/traces` whenever `selectedRunId` or `runs` updates.
- Renders 5 tabs: `Overview`, `Windowing`, `Assessment Runs`, `Quality Comparison`, and `Traces`.

### `vite-env.d.ts`
- Declares `/// <reference types="vite/client" />` so TypeScript recognizes `import.meta.env`.

---

## 5. Extension Points

1. **Integrating an Agent Loop (e.g., Topic 1):** Import `fit_with_rolling_summary` from `app.core.summarizer` and `compute_accounting` from `app.core.context` directly—no HTTP server or database required.
2. **Plugging in an LLM Summarizer:** Supply `summarizer_fn=lambda prev_summary, evicted: my_llm_call(...)` to `fit_with_rolling_summary()`. Existing timeout, retry, validation, and hard token-cap protections remain active.
3. **Adding a New Assessment Task:** Implement the task in `app/core/tasks.py`, add its literal key to `RunStartRequest.task` in `schemas.py`, dispatch it in `run_service.py` and `scripts/run_task.py`, and add a button in `App.tsx`.
