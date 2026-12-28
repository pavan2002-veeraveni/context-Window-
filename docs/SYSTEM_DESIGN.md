# System Design — Context Window Manager (Topic 2)

## 1. System Overview

The **Context Window Manager** is a full-stack application implementing **Topic 2 — Implement Context Window in Code**. It manages LLM-style prompt budgets deterministically by enforcing a hard token ceiling, performing oldest-first atomic sliding-window eviction, maintaining a bounded rolling summary memo, stress-testing 200-turn conversations, and benchmarking recall retention against pure truncation.

By default, the system operates in **deterministic offline mode** (`local-deterministic-simulator-v1`) so all features, benchmarks, and CI checks execute reproducibly without external API keys.

---

## 2. Goals & Non-Goals

### Goals
- Enforce a single, authoritative token-budget invariant across the entire backend before every model call.
- Never silently drop the primary `system` prompt or break user/assistant turn pairs during eviction.
- Keep rolling summaries strictly bounded so they cannot crowd out recent conversation history.
- Persist conversations, turns, assessment runs, eviction decisions, and secret-redacted traces in a relational database.
- Expose clean, validated REST endpoints and a responsive 5-tab SPA dashboard.
- Ship with production-style containerization, healthchecks, and a single full-stack CI/CD workflow.

### Non-Goals
- Multi-tenant authentication/RBAC (not required for the single-workspace assessment application).
- Claiming external LLM or human-graded quality from the local deterministic benchmark.
- Streaming token-by-token responses over WebSockets/SSE (polling is used for background assessment runs).

---

## 3. High-Level Architecture

```mermaid
flowchart LR
    Browser["Web Browser"] -->|HTTP :5173| Nginx["Frontend Container (Nginx 1.27)"]
    Nginx -->|"GET / (static)"| SPA["React 18 + TypeScript + Vite SPA"]
    Nginx -->|"Proxy /api/*"| API["Backend Container (FastAPI :8000)"]
    API --> Domain["Pure Domain Layer (app/core)"]
    API --> Worker["Background Worker (run_service.py)"]
    Worker --> Domain
    API --> ORM["SQLAlchemy 2 ORM"]
    Worker --> ORM
    ORM --> DB[("PostgreSQL 16 or SQLite")]
    Domain -.->|"Optional (env-gated)"| ExtLLM["External Provider API"]
```

### Layer Responsibilities

| Layer | Location | Responsibility |
| --- | --- | --- |
| **Presentation (SPA)** | `frontend/src/` | 5-tab UI, form inputs, backend readiness indicator, run polling, JSON export download. Zero authoritative token math. |
| **Edge / Reverse Proxy** | `frontend/nginx.conf` | Serves compiled SPA static assets, SPA fallback routing, security headers, gzip, and `/api/` reverse proxy to FastAPI. |
| **API / Transport** | `backend/app/api/v1.py`, `schemas.py` | HTTP routing, Pydantic v2 validation, status code mapping, background task scheduling, JSON trace export. |
| **Service / Orchestration** | `backend/app/services/run_service.py` | Background execution of assessment tasks, DB status transitions, persistence of eviction and trace records. |
| **Pure Domain Core** | `backend/app/core/` | Framework-agnostic token accounting, sliding eviction, rolling summarization, guardrails, tracing, simulator, and tasks. |
| **Persistence** | `backend/app/db.py`, `models.py`, `alembic/` | SQLAlchemy 2 ORM models, session lifecycle, readiness checks, and canonical PostgreSQL migrations. |

---

## 4. Core Runtime Flows

### 4.1 Interactive Window Fitting (`POST /api/v1/window/fit`)

```mermaid
sequenceDiagram
    participant UI as React SPA
    participant API as FastAPI (/window/fit)
    participant Core as context.py / summarizer.py
    participant DB as Database

    UI->>API: POST /api/v1/window/fit
    API->>DB: Load Conversation + ordered Turns
    API->>Core: compute_accounting() on raw history
    alt use_rolling_summary is true
        API->>Core: fit_with_rolling_summary()
        Core->>Core: Initial sliding-window eviction
        opt Evicted turns exist
            Core->>Core: Call summarizer (timeout + retry)
            Core->>Core: Validate & cap summary tokens
            Core->>Core: Re-fit with summary system note
        end
        API->>DB: Persist updated rolling_summary
    else use_rolling_summary is false
        API->>Core: fit_sliding_window() with empty summary
    end
    API-->>UI: 200 OK (raw_accounting, fitted, rolling_summary, system_prompt)
```

### 4.2 Asynchronous Assessment Run (`POST /api/v1/runs`)

```mermaid
sequenceDiagram
    participant UI as React SPA
    participant API as FastAPI (/runs)
    participant BG as BackgroundTasks
    participant Tasks as app/core/tasks.py
    participant DB as Database

    UI->>API: POST /api/v1/runs { task, limits }
    API->>DB: Insert AssessmentRun (status="queued")
    API->>BG: Schedule execute_assessment_run()
    API-->>UI: 202 Accepted
    loop Poll every 1s while queued/running
        UI->>API: GET /api/v1/runs
    end
    BG->>DB: Update status="running"
    BG->>Tasks: Run task1..task5 / guardrails / all
    BG->>DB: Persist EvictionEvent + TraceRecord rows
    BG->>DB: Update result_json, status="completed"
    UI->>API: GET /api/v1/runs/{id}/traces
    API-->>UI: 200 OK (trace events)
```

---

## 5. Key Architectural Decisions & Trade-Offs

| Decision | Chosen Approach | Alternative Considered | Rationale |
| --- | --- | --- | --- |
| **Token accounting authority** | Backend-only (`app/core/context.py`) | Client-side estimate in React | Prevents UI/backend drift and guarantees one enforced ceiling invariant. |
| **Domain isolation** | Pure Python modules with zero FastAPI/ORM imports | Inline logic inside route handlers | Enables unit testing without HTTP/DB and future reuse in agent loops (Topic 1 stretch goal). |
| **Turn eviction granularity** | Atomic `user` + `assistant` pairs | Single message eviction | Avoids orphaned assistant replies without their triggering user prompt. |
| **Rolling summary storage** | Separate `system` message prefixed with `Conversation so far: ` | Appending summary into primary system prompt | Keeps core instructions immutable and lets accounting track `system_tokens` vs. `summary_tokens` independently. |
| **Default model mode** | Deterministic local simulator | Hard dependency on OpenAI/external API | Guarantees zero-secret, reproducible offline runs and reliable CI tests. |
| **Database strategy** | PostgreSQL 16 (canonical) + SQLite (demo/test fallback) | PostgreSQL-only | Supports lightweight no-Docker demos while keeping production migrations realistic. |
| **Background execution** | FastAPI `BackgroundTasks` with DB status polling | Celery + Redis broker | Appropriate complexity for single-node assessment tasks with minimal operational footprint. |
| **Production frontend routing** | Nginx serving built SPA + `/api/` reverse proxy | Separate origins with runtime API URL | Avoids CORS complexity in production and keeps container config portable across hosts. |

---

## 6. Reliability & Failure Modes

| Failure Mode | System Behavior | HTTP / Trace Outcome |
| --- | --- | --- |
| Invalid budget (`ceiling <= 0`, `reserve < 0`, `reserve >= ceiling`) | Rejected immediately by `validate_limits()` | `400 Bad Request` / `InvalidBudgetError` |
| Protected system + summary + reserve exceeds ceiling | Refuses to drop system prompt; fails explicitly | `422 Unprocessable Entity` / `ContextBudgetExceededError` |
| Infinite loop or runaway turn count | Stopped by `StepLimiter` | `StepLimitExceededError` + `stopped_step_limit` trace |
| Slow summarizer or external provider call | Bounded by `ThreadPoolExecutor` timeout | `ProviderTimeoutError` + `timeout` trace |
| Transient upstream failure (`429`, `5xx`, `TransientProviderError`) | Retried with capped exponential backoff | `retrying` → `success` or `failed_retries_exhausted` |
| Corrupt, empty, null-byte, or oversized model output | Quarantined by `validate_model_output()` | `OutputValidationError` + `quarantined` trace |
| Database unavailable at startup/runtime | Readiness probe fails closed | `GET /api/v1/ready` returns `503 Service Unavailable` |
| Background run raises unexpected exception | Transaction rolled back; run marked failed | `status="failed"`, `error_message` saved |
| Frontend request hangs | `AbortController` aborts after 15 seconds | Clear UI error banner |

---

## 7. Scalability & Extension Path

The current single-container backend scales cleanly for interactive demos and evaluation runs. To evolve for high-concurrency production workloads:

1. **Task Queue:** Replace `BackgroundTasks` in `run_service.py` with a durable queue worker (e.g., Celery, RQ, or cloud queue) so runs survive container restarts.
2. **External Provider Adapter:** Enable `mode="external"` in `simulator.py` via environment secrets (`PROVIDER_API_KEY`, `PROVIDER_API_URL`, `PROVIDER_MODEL`) and add rate limiting.
3. **LLM-Backed Summarizer:** Pass a custom `summarizer_fn` into `fit_with_rolling_summary()` — output validation, hard token capping, timeout, and retry guardrails stay intact automatically.
4. **Authentication & Multi-Tenancy:** Add user/workspace foreign keys to `conversations` and `assessment_runs`, JWT/OIDC middleware, and strict CORS allowlists.
5. **Observability:** Forward structured JSON trace events to OpenTelemetry / centralized logging alongside Prometheus metrics.
