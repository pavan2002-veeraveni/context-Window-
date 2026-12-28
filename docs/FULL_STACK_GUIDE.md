# Context Window Full-Stack Application — Complete Documentation

> **Note:** Individual topic-specific docs are available in [docs/README.md](README.md): [SYSTEM_DESIGN.md](SYSTEM_DESIGN.md), [IMPLEMENTATION.md](IMPLEMENTATION.md), [DATABASE_DESIGN.md](DATABASE_DESIGN.md), [API_REFERENCE.md](API_REFERENCE.md), [TESTING_AND_GUARDRAILS.md](TESTING_AND_GUARDRAILS.md), [DEPLOYMENT_AND_CICD.md](DEPLOYMENT_AND_CICD.md), and [SECURITY.md](SECURITY.md).

This document explains the architecture, domain logic, API contract, database schema, frontend UI, containerization, security controls, and CI/CD pipeline for the **Context Window Manager (Topic 2)** full-stack application.

---

## 1. Purpose & Scope

The application implements **Topic 2 — Implement Context Window in Code** as a runnable, testable, containerized full-stack system covering five core capabilities plus runtime guardrails:

1. **Task 1 — Window Accounting:** Exact pre-call token budgeting for system prompt, rolling summary, conversation history, and completion reserve.
2. **Task 2 — Sliding Window Eviction:** Oldest-first eviction of atomic user/assistant turns while strictly preserving the primary system prompt.
3. **Task 3 — Rolling Summary:** Compact, bounded, deterministic memo generated from evicted turns and re-injected as a separate system message before re-fitting.
4. **Task 4 — 200-Turn Overflow Stress Test:** Feeds 200 consecutive turns through the real context manager and verifies zero overflow errors and bounded total usage.
5. **Task 5 — Quality Delta Benchmark:** Evaluates 5 predefined recall questions (`PROJECT`, `DEADLINE`, `BUDGET`, `OWNER`, `REGION`) comparing pure truncation against rolling summary.
6. **Guardrails & Tracing:** Step limiter, per-call timeout, capped exponential retry for transient failures only, output validation/quarantine, and secret-redacted structured JSON traces.

> **Benchmark Honesty:** By default, the app runs in deterministic offline mode using `local-deterministic-simulator-v1`. Recall benchmarks measure window-retention behavior in that local simulator — they are not claimed to represent external LLM or human evaluation scores.

---

## 2. High-Level Architecture

```mermaid
flowchart LR
    Browser["User Browser (SPA)"] -->|HTTP :5173| Nginx["Frontend Container (Nginx 1.27)"]
    Nginx -->|"Static Assets (/)"| SPA["React 18 + TypeScript + Vite Build"]
    Nginx -->|"Reverse Proxy (/api/*)"| API["Backend Container (FastAPI + Uvicorn :8000)"]
    API --> Core["Pure Domain Layer (app/core/*)"]
    API --> Worker["BackgroundTasks (run_service.py)"]
    Worker --> Core
    API --> ORM["SQLAlchemy 2 ORM"]
    Worker --> ORM
    ORM --> DB[("PostgreSQL 16 (prod/Docker) or SQLite (local demo)")]
    Core -.->|"Optional env-only"| ExtLLM["External Provider API (disabled by default)"]
```

### Key Architectural Principles

- **Backend-Authoritative Accounting:** All token counts, ceiling checks, evictions, and rolling summaries are computed exclusively on the backend (`app/core/`). The frontend only displays backend results.
- **Framework-Agnostic Domain Core:** Modules under `backend/app/core/` have zero FastAPI or SQLAlchemy dependencies, allowing reuse in CLIs, tests, or future agent loops.
- **Single-Origin Production Proxy:** In Docker Compose/production, Nginx serves the compiled SPA and proxies `/api/` to `http://backend:8000/api/`, eliminating cross-origin issues.
- **Dual Database Support:** PostgreSQL 16 with Alembic migrations is the canonical production/Docker database; SQLite (`sqlite:///./local_demo.db`) is supported for fast local development and CI unit/API tests.

---

## 3. Repository Structure

```text
context-window-app/
├── .github/
│   └── workflows/
│       └── ci-cd.yml                  # Single full-stack CI/CD workflow (6 jobs)
├── docs/
│   └── FULL_STACK_GUIDE.md            # This document
├── backend/
│   ├── Dockerfile                     # Multi-stage python:3.12-slim (non-root, auto-migrate)
│   ├── .dockerignore                  # Excludes caches, tests, local DBs, .env
│   ├── requirements.txt               # Pinned Python dependencies
│   ├── alembic.ini                    # Alembic configuration
│   ├── alembic/
│   │   ├── env.py                     # Reads DATABASE_URL override & app metadata
│   │   └── versions/
│   │       └── 0001_initial_schema.py # Canonical 5-table schema migration
│   ├── app/
│   │   ├── main.py                    # FastAPI app, CORS, SQLite startup table creation
│   │   ├── config.py                  # Env-based frozen Settings dataclass
│   │   ├── db.py                      # SQLAlchemy 2 engine, SessionLocal, readiness check
│   │   ├── models.py                  # ORM models (5 tables)
│   │   ├── schemas.py                 # Pydantic v2 validation schemas
│   │   ├── api/
│   │   │   └── v1.py                  # REST API router (/api/v1)
│   │   ├── services/
│   │   │   └── run_service.py         # Background execution & trace/eviction persistence
│   │   └── core/
│   │       ├── context.py             # Window accounting & oldest-first sliding eviction
│   │       ├── summarizer.py          # Deterministic rolling memo & bounded re-fit
│   │       ├── tokens.py              # Tokenizer ABC (tiktoken + deterministic fallback)
│   │       ├── guardrails.py          # StepLimiter, timeout/retry, output quarantine
│   │       ├── errors.py              # Typed domain exception hierarchy
│   │       ├── simulator.py           # Local simulator & optional external LLM adapter
│   │       ├── tracer.py              # Secret-redacted structured JSON TraceRecorder
│   │       └── tasks.py               # Tasks 1–5 + guardrails demo runners
│   ├── scripts/
│   │   ├── run_task.py                # CLI runner for tasks & trace export
│   │   └── secret_scan.py             # Regex-based repository secret scanner
│   └── tests/
│       ├── test_domain.py             # 15 domain, task, and guardrail unit tests
│       └── test_api.py                # 3 REST API integration tests
├── frontend/
│   ├── Dockerfile                     # Multi-stage (deps -> development / builder -> production)
│   ├── .dockerignore                  # Excludes node_modules, dist, logs, .env
│   ├── nginx.conf                     # SPA fallback, /api proxy, security headers, gzip
│   ├── package.json / package-lock.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── index.html
│   └── src/
│       ├── main.tsx                   # React entrypoint
│       ├── api.ts                     # Typed fetch client (15s timeout, error parsing)
│       ├── App.tsx                    # 5-tab SPA UI
│       └── styles.css                 # Application styling
├── traces/                            # Pre-captured sample JSON trace files
├── docker-compose.yml                 # Full-stack Compose (db, backend, frontend)
├── Makefile                           # Convenience commands (up, down, test, assess, secret-scan)
├── .env.example                       # Environment variable template
├── .gitignore
└── README.md                          # Quick-start overview
```

---

## 4. End-to-End Request & Data Flows

### 4.1 Window Fit Flow (`POST /api/v1/window/fit`)

```mermaid
sequenceDiagram
    participant UI as React SPA
    participant Nginx as Nginx Proxy
    participant API as FastAPI (/window/fit)
    participant Core as context.py / summarizer.py
    participant DB as PostgreSQL / SQLite

    UI->>Nginx: POST /api/v1/window/fit
    Nginx->>API: Proxy request
    API->>DB: Load Conversation + ordered Turns
    API->>Core: compute_accounting() (raw state)
    alt use_rolling_summary = true
        API->>Core: fit_with_rolling_summary()
        Core->>Core: Initial sliding window fit
        opt Turns were evicted
            Core->>Core: Summarize evicted turns (bounded + validated)
            Core->>Core: Re-fit with updated summary note
        end
        API->>DB: Persist updated rolling_summary
    else use_rolling_summary = false
        API->>Core: fit_sliding_window() (summary="")
    end
    API-->>UI: { raw_accounting, fitted, rolling_summary, system_prompt }
```

### 4.2 Background Assessment Run Flow (`POST /api/v1/runs`)

```mermaid
sequenceDiagram
    participant UI as React SPA
    participant API as FastAPI (/runs)
    participant BG as BackgroundTasks (run_service.py)
    participant Tasks as app/core/tasks.py
    participant DB as PostgreSQL / SQLite

    UI->>API: POST /api/v1/runs { task, limits }
    API->>DB: Insert AssessmentRun (status="queued")
    API->>BG: Schedule execute_assessment_run()
    API-->>UI: 202 Accepted (run metadata)
    loop Every 1s while queued/running
        UI->>API: GET /api/v1/runs
    end
    BG->>DB: Update status="running"
    BG->>Tasks: Execute task1..task5 / guardrails / all
    BG->>DB: Insert EvictionEvent + TraceRecord rows
    BG->>DB: Save result_json, status="completed", completed_at
    UI->>API: GET /api/v1/runs/{id}/traces
    API-->>UI: Paginated structured trace events
```

---

## 5. Backend Domain Layer (`backend/app/core/`)

### 5.1 Tokenization (`tokens.py`)

All token accounting goes through the abstract `Tokenizer` contract with consistent per-message framing overhead:

- `MESSAGE_OVERHEAD_TOKENS = 4` added to every message (`role` + framing cost).
- **`TiktokenTokenizer` (`tiktoken:cl100k_base`):** Used automatically when `TOKENIZER_KIND=auto` and `tiktoken` is installed, or forced with `TOKENIZER_KIND=tiktoken`.
- **`DeterministicFakeTokenizer` (`deterministic-local-word-v1`):** Regex word/punctuation counter (`\w+|[^\w\s]`) used for offline tests, CI determinism, or fallback when `tiktoken` is unavailable.

### 5.2 Hard Ceiling Invariant & Window Accounting (`context.py`)

Defined once and enforced before every model call:

- `input_tokens = system_tokens + summary_tokens + history_tokens`
- `total_reserved_usage = input_tokens + completion_reserve`
- `free_tokens = context_ceiling - total_reserved_usage`
- `fits = (total_reserved_usage <= context_ceiling)`

Budget validation (`validate_limits`) enforces:
- `context_ceiling > 0`
- `completion_reserve >= 0`
- `completion_reserve < context_ceiling`

**Sliding Eviction (`fit_sliding_window`):**
1. Builds protected head messages: primary `system` prompt + optional `system` note prefixed with `"Conversation so far: "`.
2. Fails with `ContextBudgetExceededError` if `head_tokens + completion_reserve > context_ceiling`.
3. Groups consecutive `user` + `assistant` messages into atomic turn units (`keep_turns_atomic=True`) so half-turns are not orphaned.
4. Scans backward from newest to oldest, keeping contiguous recent turns until adding the next older unit would exceed the ceiling; all earlier units are evicted and logged in `eviction_log`.
5. Recomputes accounting and asserts `accounting.fits`.

### 5.3 Rolling Summarizer (`summarizer.py`)

When `fit_sliding_window` evicts turns, `fit_with_rolling_summary`:
1. Calls `deterministic_summarize` (or a custom `summarizer_fn`) inside `call_with_timeout_and_retry`.
2. Extracts high-signal structured facts matching `FACT|DECISION|BUDGET|DEADLINE|OWNER|REGION|PROJECT|CODE|TARGET|SLA|ALERT` (`_FACT_RE`) and preserves existing memo items deduplicated by lowercase text.
3. Prioritizes structured facts first, then fills remaining budget with up to 6 recent fallback snippets (`role: first 80 chars`).
4. Validates output with `validate_model_output` (max chars = `summary_max_tokens * 12`).
5. Enforces a hard word-level token cap `<= summary_max_tokens` even for custom summarizers.
6. Re-runs `fit_sliding_window` with the updated rolling summary injected as a separate system note so the combined total always fits.

### 5.4 Guardrails & Error Hierarchy (`guardrails.py`, `errors.py`)

| Guardrail / Error | Category | Behavior |
| --- | --- | --- |
| `InvalidBudgetError` | `invalid_budget` | Raised for non-positive ceiling, negative reserve, `reserve >= ceiling`, or `summary_max_tokens < 10`. |
| `ContextBudgetExceededError` | `budget_exceeded` | Raised when protected system + summary + reserve exceeds `context_ceiling`. |
| `StepLimiter` / `StepLimitExceededError` | `step_limit_exceeded` | Stops loops once `steps > max_steps` and records a `stopped_step_limit` trace event. |
| `call_with_timeout_and_retry` / `ProviderTimeoutError` | `timeout` | Runs callables in a `ThreadPoolExecutor(max_workers=1)` with finite `future.result(timeout=timeout_s)`. |
| `TransientProviderError` | `transient_error` | Only exception class eligible for capped exponential retry (`base_backoff_s * 2^(attempt-1)`). |
| `validate_model_output` / `OutputValidationError` | `output_quarantined` | Rejects non-string, empty/whitespace, oversized, null-byte (`\x00`), or `[CORRUPT_OUTPUT]` payloads and traces `quarantined`. |

### 5.5 Structured Tracing & Secret Redaction (`tracer.py`)

`TraceRecorder` collects timestamped `TraceEvent` objects (`timestamp_utc`, `run_id`, `operation`, `attempt`, `timeout_s`, `duration_ms`, `token_accounting`, `outcome`, `failure_category`, `metadata`). Before storing or exporting, `redact_secrets` recursively replaces:
- Keys containing `api_key`, `authorization`, `secret`, `password`, or `token_key` with `"[REDACTED]"`.
- Strings matching `api_key/authorization/bearer/token/secret/password = ...`, `sk-...`, or `AIza...`.

### 5.6 Model Simulator & Optional Provider (`simulator.py`)

- **Default (`mode="local"`):** `local_deterministic_complete` inspects only the messages currently inside the fitted window (system + rolling summary + kept history) to answer queries for `PROJECT`, `DEADLINE`, `BUDGET`, `OWNER`, `REGION`, `SLA`, and `CODE`. If an early fact was evicted without being summarized, it honestly returns `UNKNOWN`.
- **Optional (`mode="external"`):** Reads `PROVIDER_API_KEY`, `PROVIDER_API_URL`, and `PROVIDER_MODEL` exclusively from environment variables, uses `httpx.post`, maps HTTP `429` and `5xx` to `TransientProviderError` for retry, and validates output before returning.

### 5.7 Assessment Tasks & Task 5 Rubric (`tasks.py`)

| Task Key | Function | Purpose |
| --- | --- | --- |
| `task1` | `run_task1_accounting` | Computes and traces pre-call token accounting. |
| `task2` | `run_task2_sliding_window` | Evicts oldest turns across 12 pairs under tight ceiling while preserving system prompt. |
| `task3` | `run_task3_rolling_summary` | Seeds 4 key facts + 10 update pairs and proves bounded summary re-injection. |
| `task4` | `run_task4_overflow` | Processes 200 turns with `StepLimiter(max_steps=250)` and proves `overflow_errors == 0`. |
| `task5` | `run_task5_quality_delta` | Compares truncation vs. rolling summary on 5 facts after 18 filler turns (`1.0` if expected value appears case-insensitively, else `0.0`). |
| `guardrails` | `run_guardrails_demo` | Intentionally triggers step limit, timeout, transient retry recovery, budget rejection, and output quarantine. |
| `all` | All of the above | Runs every task and guardrails suite in a single run. |

---

## 6. REST API Reference (`/api/v1`)

Interactive OpenAPI docs are available at `http://localhost:8000/docs` when running the backend.

| Method | Path | Success | Errors | Description |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/health` | `200` | — | Lightweight liveness probe (`status: "ok"`). Used by container healthcheck. |
| `GET` | `/api/v1/ready` | `200` | `503` | Readiness probe checking DB (`SELECT 1`) and resolving active tokenizer name. |
| `POST` | `/api/v1/conversations` | `201` | `400`, `422` | Create a conversation (`title` 1–200 chars, `system_prompt` 1–10,000, `context_ceiling` 32–128,000, `completion_reserve` 0–32,000, `summary_max_tokens` 10–4,000). |
| `GET` | `/api/v1/conversations` | `200` | `422` | List conversations with turns (`limit` 1–100, `offset` >= 0), newest `updated_at` first. |
| `GET` | `/api/v1/conversations/{id}` | `200` | `404` | Retrieve a single conversation with ordered turns. |
| `PATCH` | `/api/v1/conversations/{id}/limits` | `200` | `400`, `404`, `422` | Update ceiling, reserve, and summary token cap. |
| `POST` | `/api/v1/conversations/{id}/turns` | `201` | `404`, `422` | Append a `user` or `assistant` turn (1–20,000 chars); computes and stores `token_count`. |
| `POST` | `/api/v1/window/fit` | `200` | `404`, `422` | Run backend accounting and sliding window fit (with or without rolling summary). Persists updated `rolling_summary` when enabled. |
| `POST` | `/api/v1/runs` | `202` | `400`, `422` | Queue background assessment run (`task1`–`task5`, `guardrails`, `all`, `total_turns` 10–500). |
| `GET` | `/api/v1/runs` | `200` | `422` | List assessment runs (`limit` 1–100, `offset` >= 0), newest first. |
| `GET` | `/api/v1/runs/{id}` | `200` | `404` | Fetch run status, config, results, or error message. |
| `GET` | `/api/v1/runs/{id}/traces` | `200` | `404` | Paginated trace events (`limit` 1–500, `offset` >= 0). |
| `GET` | `/api/v1/runs/{id}/export` | `200` | `404` | Download full run trace JSON (`Content-Disposition: attachment`). |

---

## 7. Database Schema & Migrations

Canonical migration: [0001_initial_schema.py](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/backend/alembic/versions/0001_initial_schema.py). All foreign keys use `ON DELETE CASCADE`.

```mermaid
erDiagram
    conversations ||--o{ turns : "has ordered"
    assessment_runs ||--o{ eviction_events : "records"
    assessment_runs ||--o{ trace_records : "emits"

    conversations {
        string_36 id PK
        string_200 title
        text system_prompt
        text rolling_summary
        int context_ceiling
        int completion_reserve
        int summary_max_tokens
        timestamptz created_at
        timestamptz updated_at
    }
    turns {
        string_36 id PK
        string_36 conversation_id FK
        int sequence_no
        string_32 role
        text content
        int token_count
        timestamptz created_at
    }
    assessment_runs {
        string_36 id PK
        string_64 task_name
        string_32 status
        string_64 tokenizer_name
        json config_json
        json result_json
        text error_message
        timestamptz created_at
        timestamptz completed_at
    }
    eviction_events {
        string_36 id PK
        string_36 run_id FK
        int turn_index
        json roles_json
        int tokens_freed
        text reason
        timestamptz created_at
    }
    trace_records {
        string_36 id PK
        string_36 run_id FK
        string_64 operation
        int attempt
        string_64 outcome
        string_64 failure_category
        int duration_ms
        json payload_json
        timestamptz created_at
    }
```

### Migration Behavior

- **PostgreSQL (Docker / Production):** `backend/Dockerfile` automatically executes `alembic upgrade head` when `DATABASE_URL` starts with `postgresql`. Alembic reads `DATABASE_URL` from the environment (`alembic/env.py`).
- **SQLite (Local Demo / Unit Tests):** `app/main.py` calls `Base.metadata.create_all(bind=engine)` on FastAPI startup when `DATABASE_URL` starts with `sqlite`.

---

## 8. Frontend Architecture (`frontend/`)

Built with React 18, TypeScript (strict mode), and Vite 6.

- **`src/api.ts`:** Typed HTTP client targeting `import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1"`. Uses an `AbortController` with a **15-second timeout** and extracts structured FastAPI `detail` error messages.
- **`src/App.tsx`:** Single-page interface with persistent backend readiness badge, error banner, 1-second background polling while any run is `queued` or `running`, and 5 accessible tabs (`role="tablist"`):
  1. **Overview:** Quick launch buttons (`Run All 5 Tasks + Guardrails`, `Run 200-Turn Overflow`, `Run Quality Delta`) and KPI summary of the latest completed overflow run.
  2. **Windowing:** Create conversations with custom ceiling/reserve/summary limits, append `user`/`assistant` turns, toggle rolling summary, trigger `POST /api/v1/window/fit`, and inspect raw/fitted metrics, protected system prompt, rolling memo, kept history, and evicted history.
  3. **Assessment Runs:** Launch any individual task or `all`, inspect run table (ID, task, status badge, tokenizer, UTC timestamp), jump to trace view, or download JSON export.
  4. **Quality Comparison:** Displays honest benchmark disclaimer label, rubric, aggregate truncation vs. rolling summary scores, delta, and per-question comparison table.
  5. **Traces:** Run selector and structured table showing UTC timestamp, operation, attempt, duration (ms), outcome badge, and failure category (up to 100 events inline; full export via download button).

---

## 9. Configuration & Environment Variables

Copy [.env.example](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/.env.example) to `.env` for local overrides (`.env` is gitignored).

| Variable | Default | Scope | Purpose |
| --- | --- | --- | --- |
| `POSTGRES_USER` | `postgres` | Compose / DB | PostgreSQL superuser name |
| `POSTGRES_PASSWORD` | `postgres` | Compose / DB | PostgreSQL password (override in production) |
| `POSTGRES_DB` | `context_window` | Compose / DB | Database name |
| `DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:5432/context_window` | Backend | SQLAlchemy DB connection URL (`sqlite:///./local_demo.db` for local demo) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Backend | Comma-separated allowed CORS origins |
| `TOKENIZER_KIND` | `auto` | Backend | `auto` (`tiktoken` if installed else fallback), `tiktoken`, or `deterministic` |
| `DEFAULT_CONTEXT_CEILING` | `400` | Backend | Default hard token ceiling for runs |
| `DEFAULT_COMPLETION_RESERVE` | `80` | Backend | Default reserved completion tokens |
| `DEFAULT_SUMMARY_MAX_TOKENS` | `100` | Backend | Default max token cap for rolling summary |
| `DEFAULT_MAX_STEPS` | `250` | Backend | Default step limit cap |
| `DEFAULT_TIMEOUT_S` | `5.0` | Backend | Default per-call timeout (seconds) |
| `DEFAULT_MAX_RETRIES` | `3` | Backend | Default max retry attempts for transient errors |
| `PROVIDER_API_KEY` | *(empty)* | Backend | Optional external LLM API key (never committed) |
| `PROVIDER_API_URL` | *(empty)* | Backend | Optional external OpenAI-compatible endpoint URL |
| `PROVIDER_MODEL` | `gpt-4o-mini` | Backend | Model identifier when external mode is enabled |
| `VITE_API_BASE_URL` | `/api/v1` (Docker prod) / `http://localhost:8000/api/v1` (local dev) | Frontend (build-time) | Base URL compiled into Vite bundle |

---

## 10. Containerization (Docker & Compose)

### Backend ([backend/Dockerfile](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/backend/Dockerfile))
- **Stage 1 (`builder`):** `python:3.12-slim` builds an isolated virtual environment at `/opt/venv` from `requirements.txt`.
- **Stage 2 (`runtime`):** Copies `/opt/venv`, `alembic.ini`, `alembic/`, `app/`, and `scripts/` into a clean image, runs as unprivileged user `appuser` (UID `10001`), defines an HTTP `/api/v1/health` `HEALTHCHECK`, runs `alembic upgrade head` automatically when `DATABASE_URL` uses PostgreSQL, and starts `uvicorn` with `exec` for clean SIGTERM handling.

### Frontend ([frontend/Dockerfile](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/frontend/Dockerfile) + [frontend/nginx.conf](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/frontend/nginx.conf))
- **Stage `deps`:** Installs dependencies cleanly (`npm ci` when `package-lock.json` is present).
- **Target `development`:** Runs Vite dev server with HMR on port `5173`.
- **Target `builder`:** Runs `npm run build` with configurable build arg `VITE_API_BASE_URL`.
- **Target `production`:** Serves `/app/dist` via `nginx:1.27-alpine` with SPA fallback (`try_files`), `/api/` reverse proxy to `http://backend:8000/api/`, security headers, gzip compression, immutable caching for `/assets/`, and a `/nginx-health` check endpoint.

### Docker Compose ([docker-compose.yml](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/docker-compose.yml))
- Starts `db` (`postgres:16-alpine` with named volume `pgdata`) → waits for `pg_isready` → starts `backend` (auto-runs Alembic migrations) → waits for `/api/v1/ready` → starts `frontend` (`target: production`, mapped `5173:80`).
- All services have healthchecks and `restart: unless-stopped`.

```bash
# Production-like containerized stack
cp .env.example .env
docker compose up --build

# Rebuild cleanly and wipe database volume
docker compose down -v
docker compose up --build

# Build frontend development target standalone
docker build --target development -t context-window-frontend:dev ./frontend
```

---

## 11. Running Locally (Without Docker)

```bash
# Terminal 1 — Backend (SQLite demo mode)
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux:        source .venv/bin/activate
pip install -r requirements.txt
DATABASE_URL=sqlite:///./local_demo.db uvicorn app.main:app --reload --port 8000

# Terminal 2 — Frontend
cd frontend
npm install
npm run dev
```

On Windows PowerShell, set `DATABASE_URL` with `$env:DATABASE_URL="sqlite:///./local_demo.db"` before running `python -m uvicorn app.main:app --reload --port 8000`.

### CLI Assessment & Secret Scan

```bash
# Run all tasks and save traces
PYTHONPATH=backend python -m scripts.run_task --task all --save-traces traces

# Run tests
PYTHONPATH=backend pytest backend/tests -v

# Run secret hygiene scan
python backend/scripts/secret_scan.py .
```

---

## 12. Full-Stack CI/CD Pipeline

The single workflow file [.github/workflows/ci-cd.yml](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/.github/workflows/ci-cd.yml) orchestrates the complete pipeline from security scanning through deployment.

```mermaid
flowchart LR
    Trigger["Push / PR / Tag / Manual"] --> Sec["1. security-scan"]
    Trigger --> BE["2. backend-ci (PG16 + Alembic + Pytest + Tasks)"]
    Trigger --> FE["3. frontend-ci (npm ci + tsc + vite build)"]
    Sec --> Smoke["4. docker-smoke-test (Compose + E2E)"]
    BE --> Smoke
    FE --> Smoke
    Smoke -->|"non-PR only"| Pub["5. publish-images (GHCR)"]
    Pub -->|"main/master/v* tag"| Deploy["6. deploy (production env gate)"]
```

### Pipeline Stages

1. **`security-scan`:** Blocks tracked `.env` files (excluding `.env.example`) and runs `backend/scripts/secret_scan.py`.
2. **`backend-ci`:** Spins up a live `postgres:16-alpine` service container, tests migration reversibility (`alembic upgrade head` → `downgrade base` → `upgrade head`), verifies Postgres connectivity, runs `pytest backend/tests -v`, runs all 5 assessment tasks + guardrails, and uploads `ci-traces/*.json` artifacts (14-day retention).
3. **`frontend-ci`:** Runs `npm ci`, `npx tsc --noEmit`, `npm run build` with `VITE_API_BASE_URL=/api/v1`, and uploads `frontend/dist` (7-day retention).
4. **`docker-smoke-test`:** Validates `docker compose config --quiet`, boots the full containerized stack (`docker compose up -d --build`), waits for `/api/v1/ready`, checks `/nginx-health` and `/api/` reverse proxying, runs a live Python E2E smoke test (`POST /conversations` → `turns` → `window/fit` → `runs/task5` → poll completion → `export`), dumps logs on failure, and always runs `docker compose down -v`.
5. **`publish-images`:** On pushes to `main`/`master` or `v*` tags, builds and pushes both `backend` (`target: runtime`) and `frontend` (`target: production`) images to GHCR (`ghcr.io/<repo>-backend` and `ghcr.io/<repo>-frontend`) with branch, semver, SHA, and `latest` tags plus GHA layer caching.
6. **`deploy`:** Protected by the GitHub `production` environment. Triggers `secrets.DEPLOY_WEBHOOK_URL` with the published image tags when configured; otherwise logs the published tags cleanly and exits `0`.

### Required Repository Setup for Full CD
- Initialize Git at the project root (`context-window-app/context-window-app/`) so `.github/workflows/ci-cd.yml` sits at the repository root.
- Enable **Actions → Read and write permissions** (already requested per-job via `packages: write`) so `GITHUB_TOKEN` can push to GHCR.
- Optionally configure a `production` GitHub Environment with secret `DEPLOY_WEBHOOK_URL` (and required reviewers if manual approval is desired).

---

## 13. Security & Operational Hygiene

- **No hardcoded secrets:** All credentials/API keys are read strictly from environment variables; `secret_scan.py` and CI block accidental commits.
- **Least-privilege container execution:** Backend container runs as non-root `appuser` (UID `10001`).
- **Strict input validation:** Pydantic v2 enforces min/max bounds on titles, prompts, turns, token ceilings, reserves, summary caps, and pagination parameters.
- **Output quarantine & trace redaction:** Corrupt/empty/oversized outputs are rejected before persistence; traces recursively scrub secret-like values.
- **Security headers & proxy timeouts:** Nginx sets `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, and bounded upstream timeouts (`60s` read, `10s` connect).
- **Resilience:** All external/summarizer calls enforce finite timeouts, capped exponential retries for transient errors only, and hard step limits.

---

## 14. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `docker: failed to connect to the docker API` | Docker Desktop daemon is stopped | Start Docker Desktop and wait until the engine is ready before running `docker compose up --build`. |
| Backend exits on startup with `relation "conversations" does not exist` | PostgreSQL started without Alembic migration | Confirm `DATABASE_URL` starts with `postgresql` (container auto-runs `alembic upgrade head`) or run `alembic upgrade head` inside `backend/`. |
| Frontend shows `Backend Unavailable` in local dev | Backend not running on `:8000` or CORS mismatch | Start FastAPI on port `8000`, confirm `CORS_ORIGINS` includes `http://localhost:5173`, and click **Refresh**. |
| `422 Unprocessable Entity` on `/api/v1/window/fit` | Protected system prompt + summary + reserve exceeds `context_ceiling` | Increase `context_ceiling` or reduce `completion_reserve` / `summary_max_tokens`. |
| `ModuleNotFoundError: No module named 'alembic'` or `'psycopg'` locally | Lightweight SQLite-only Python env | Use `DATABASE_URL=sqlite:///./local_demo.db` locally, or install `backend/requirements.txt` inside a venv. |
| Frontend `npm ci` fails in CI | Out-of-sync `package-lock.json` | Run `npm install` in `frontend/` and commit the updated `package-lock.json`. |
