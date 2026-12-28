# Project Report — Context Window Manager (Topic 2)

**Planning · Implementation · Execution · Testing · Results**

- **Live Production URL:** https://context-window-app.vercel.app
- **Source Repository:** https://github.com/pavan2002-veeraveni/context-Window-
- **Latest Verified CI/CD Pipeline:** https://github.com/pavan2002-veeraveni/context-Window-/actions/runs/52238338893
- **Vercel Production Deployment:** `dpl_FDpzGYcwDTHhGbR7KBWHX1fmjbZX` (Neon Postgres + Vercel Services)
- **Date:** 2026-12-28

---

## 1. Executive Summary

The **Context Window Manager** is a production-styled, full-stack application implementing **Topic 2 — Implement Context Window in Code**. It enforces deterministic token budgeting, oldest-first atomic sliding-window eviction, bounded rolling summaries, 200-turn overflow resilience, and measurable truncation-vs.-summary quality comparison—wrapped in role-based access control (**Admin**, **Operator**, **Viewer**), a responsive React 18 SPA, containerization with Docker Compose/Nginx, an automated 6-job GitHub Actions CI/CD pipeline, and live cloud deployment on Vercel Services + Neon PostgreSQL.

> **Evaluation Honesty:** Benchmark recall scores are produced by a deterministic local simulator (`local-deterministic-simulator-v1`) with no external LLM API calls required. Results explicitly carry this label and are never presented as external LLM or human evaluation scores.

---

## 2. Planning

### 2.1 Objectives & Requirements

| Requirement | Acceptance Criteria |
| --- | --- |
| **Task 1 — Window Accounting** | Single hard ceiling invariant (`input_tokens + completion_reserve <= context_ceiling`), explicit tokenizer identifier, consistent 4-token per-message overhead. |
| **Task 2 — Sliding Window Eviction** | Evict oldest complete turns first; never drop primary `system` prompt; record eviction log with freed tokens and reason. |
| **Task 3 — Rolling Summary** | Fold evicted turns into a compact memo re-injected as a separate system note (`Conversation so far: `); enforce hard token cap and validate/quarantine corrupt output. |
| **Task 4 — 200-Turn Overflow Stress Test** | Process 200 turns continuously through the real window manager with `0` overflow errors and bounded total usage. |
| **Task 5 — Quality Delta Comparison** | Evaluate 5 predefined recall questions (`PROJECT`, `DEADLINE`, `BUDGET`, `OWNER`, `REGION`) comparing pure truncation vs. rolling summary with explicit scoring rubric. |
| **Runtime Guardrails & Tracing** | Hard step limiter, finite non-blocking per-call timeout, capped exponential retry (transient errors only), output quarantine, and secret-redacted JSON traces. |
| **Role-Based Access Control (RBAC)** | Secure login/registration with `admin`, `operator`, and `viewer` roles enforced across API endpoints, DB audit fields, and UI modules. |
| **Full-Stack Delivery** | React/Vite SPA, FastAPI backend, PostgreSQL 16 (with Alembic migrations) + SQLite local demo mode, Docker/Nginx, separate topic docs, single CI/CD pipeline, and Vercel production deployment. |

### 2.2 Architecture Plan

```mermaid
flowchart LR
    User["Browser Client"] -->|"HTTPS / Same-Origin"| Edge["Vercel Services / Nginx Proxy"]
    Edge -->|"GET /*"| SPA["React 18 + TypeScript + Vite SPA"]
    Edge -->|"/api/v1/*"| API["FastAPI Backend + RBAC"]
    API --> Core["Pure Domain Core (app/core/*)"]
    API --> Service["Run & Auth Services (app/services/*)"]
    Service --> Core
    API --> ORM["SQLAlchemy 2 ORM"]
    Service --> ORM
    ORM --> DB[("Neon Postgres / PostgreSQL 16 / SQLite")]
```

### 2.3 Key Design Decisions

| Area | Decision | Rationale |
| --- | --- | --- |
| **Accounting authority** | Backend-only (`app/core/context.py`) | Eliminates client/server drift; guarantees one enforced ceiling. |
| **Domain isolation** | Pure Python modules in `app/core/` | Framework-agnostic, fast to test, reusable inside agent loops. |
| **Turn atomicity** | Evict `user` + `assistant` pairs together | Prevents broken half-turns from corrupting conversation context. |
| **Auth cryptography** | Stdlib `scrypt` + HS256 JWT (`app/core/auth.py`) | Zero fragile C dependencies; works identically in local, Docker, CI, and Vercel runtimes. |
| **Least-privilege signup** | Self-registration always assigns `viewer` | Blocks privilege escalation via tampered signup payloads. |
| **Database strategy** | PostgreSQL 16 (Docker/CI) + Neon Postgres (Vercel) + SQLite (local demo/tests) | Supports zero-setup local demos and real relational production deployments. |
| **Frontend routing** | Same-origin `/api/v1` via Nginx (Docker) and Vercel Services (cloud) | Eliminates CORS drift across preview, staging, and production hosts. |

### 2.4 Delivery Milestones

1. **Runtime & Baseline Audit:** Verified local environment, installed frontend dependencies, ran backend and frontend locally in SQLite demo mode.
2. **Dockerization & Modular Docs:** Built multi-stage `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `.dockerignore` files, updated `docker-compose.yml`, and authored separate topic-focused docs under `docs/`.
3. **CI/CD & GitHub Integration:** Built single full-stack `.github/workflows/ci-cd.yml`, initialized Git on `main`, pushed to GitHub, fixed validation/Alembic issues, and reached full green pipeline.
4. **Full-Stack Quality Audit & Hardening:** Audited every module, fixed 8 real defects (blocking timeouts, `500` on invalid budget, `sequence_no` calculation, dropped evictions on `task="all"`, API/step-cap mismatch, FastAPI deprecation, expanded secret redaction, UI sync/error polish).
5. **RBAC Login & Rich UI Redesign:** Added `users` table + migration `0002`, salted `scrypt` + HS256 JWT auth, role-gated API routes & UI tabs, rich responsive CSS design system, and segmented token budget meter.
6. **Vercel Cloud Deployment:** Configured `vercel.json` (Vercel Services Beta), provisioned Neon Postgres (`context-window-db`), set encrypted `AUTH_SECRET_KEY`, fixed concurrent cold-start table creation with `pg_advisory_lock`, deployed live to production, and verified end-to-end.

---

## 3. Implementation

### 3.1 Backend Architecture (`backend/`)

| Module | Purpose |
| --- | --- |
| `app/core/tokens.py` | Abstract `Tokenizer` contract (`MESSAGE_OVERHEAD_TOKENS = 4`), `TiktokenTokenizer` (`tiktoken:cl100k_base`), and `DeterministicFakeTokenizer` (`deterministic-local-word-v1`). |
| `app/core/context.py` | `validate_limits`, `compute_accounting`, `build_head_messages`, atomic `_group_into_turns`, and oldest-first `fit_sliding_window`. |
| `app/core/summarizer.py` | `deterministic_summarize` with structured fact regex (`_FACT_RE`), deduplication, hard token cap, and `fit_with_rolling_summary` re-fit loop. |
| `app/core/guardrails.py` | `StepLimiter`, non-blocking `call_with_timeout_and_retry` (`pool.shutdown(wait=False, cancel_futures=True)`), and `validate_model_output` quarantine. |
| `app/core/errors.py` | Typed exception hierarchy (`InvalidBudgetError`, `ContextBudgetExceededError`, `StepLimitExceededError`, `ProviderTimeoutError`, `TransientProviderError`, `OutputValidationError`). |
| `app/core/tracer.py` | Structured `TraceRecorder` with recursive `redact_secrets` (`api_key`, `authorization`, `bearer`, `token`, `secret`, `password`, `sk-...`, `AIza...`, `AKIA...`). |
| `app/core/simulator.py` | Deterministic `local-deterministic-simulator-v1` and optional env-gated external provider HTTP adapter. |
| `app/core/tasks.py` | Runners for `task1`–`task5` and `guardrails` demo. |
| `app/core/auth.py` | Salted `scrypt` password hashing, constant-time verification, HS256 JWT create/decode, and `ROLE_PERMISSIONS` matrix. |
| `app/config.py` | Environment-driven frozen `Settings`; auto-normalizes `postgres://` and `postgresql://` URLs to `postgresql+psycopg://`. |
| `app/models.py` | SQLAlchemy 2 ORM models for `users`, `conversations`, `turns`, `assessment_runs`, `eviction_events`, and `trace_records` (with `created_by` audit FKs). |
| `app/schemas.py` | Strict Pydantic v2 validation bounds across auth, conversations, limits, turns, window fitting, and runs (`total_turns` capped `10..250`). |
| `app/services/auth_service.py` | Idempotent demo role seeding (`admin`, `operator`, `viewer`), Bearer token verification, and `require_roles(...)` dependency factory. |
| `app/services/run_service.py` | Persists run lifecycle transitions, nested and single-task `eviction_log` rows, and trace records. |
| `app/api/auth.py` | `/api/v1/auth` endpoints (`login`, `register`, `me`, `logout`, admin-only `users` list & role update with self-demote guard). |
| `app/api/v1.py` | Role-gated `/api/v1` endpoints; public `/health` and `/ready`; inline serverless execution when `VERCEL` env var is set. |
| `app/main.py` | FastAPI `lifespan` handler with `pg_advisory_lock(734201)` guarding concurrent serverless PostgreSQL schema creation, demo seeding, and CORS. |

### 3.2 Database Migrations (`backend/alembic/versions/`)
- **`0001_initial_schema.py`:** Creates `conversations`, `turns`, `assessment_runs`, `eviction_events`, and `trace_records` with foreign-key cascades and lookup indexes.
- **`0002_add_users_and_rbac.py`:** Adds `users` table (unique indexed `username`, indexed `role`) and nullable `created_by` FK columns on `conversations` and `assessment_runs` (`ON DELETE SET NULL`).

### 3.3 Frontend SPA (`frontend/src/`)
- **`api.ts`:** Typed fetch client with Bearer auth header injection, 15-second `AbortController` timeout, structured error extraction, and authenticated blob trace downloads.
- **`App.tsx`:** Session-restoring Sign In / Register screen with role capability overview cards and quick-fill demo buttons; authenticated workspace featuring:
  - **Overview:** Role permissions summary, quick task controls (role-gated), latest overflow & quality KPI snapshots.
  - **Windowing:** Conversation creation, budget inputs synced on selection, turn append, **Save Limits**, **Run Window Fit**, segmented **Token Budget Meter**, system prompt, rolling memo, kept vs. evicted message views.
  - **Assessment Runs:** Launch `task1`–`task5`, `guardrails`, or `all`; live 1s polling; failed-run error display; trace jump and authenticated JSON export.
  - **Quality Comparison:** Honest local benchmark banner, rubric, aggregate & per-question truncation vs. rolling summary table with signed delta badges.
  - **Traces:** Run selector, truncation notice above 100 displayed rows, structured telemetry table, full JSON download.
  - **Users & Roles (Admin only):** Role counts, promote/demote selector, account disable/enable toggle with self-protection.
- **`styles.css`:** Responsive dark slate design system with layered gradients, frosted cards, color-coded role pills, segmented token bar, accessible focus rings, hoverable tables, and mobile breakpoints.

### 3.4 Infrastructure & Automation
- **Docker & Compose:** Multi-stage `backend/Dockerfile` (`python:3.12-slim`, non-root UID `10001`, auto Alembic upgrade on Postgres), multi-stage `frontend/Dockerfile` (`development` & `production` Nginx 1.27 targets), `frontend/nginx.conf` (SPA fallback, `/api/` proxy, security headers, gzip), `.dockerignore` files, and `docker-compose.yml` with chained healthchecks.
- **GitHub Actions (`.github/workflows/ci-cd.yml`):** Single 6-job pipeline (`security-scan`, `backend-ci`, `frontend-ci`, `docker-smoke-test`, `publish-images` to GHCR, `deploy` production gate).
- **Vercel Deployment (`vercel.json` + `.vercelignore`):** Vercel Services config combining `frontend` (`vite`) and `backend` (`fastapi`, `app.main:app`) in one deployment connected to Neon Postgres (`context-window-db`).

---

## 4. Execution

### 4.1 Execution Modes Supported

| Mode | Command / Endpoint | Database |
| --- | --- | --- |
| **Local Dev (No Docker)** | Backend: `DATABASE_URL=sqlite:///./local_demo_rbac.db python -m uvicorn app.main:app --reload --port 8000` · Frontend: `npm run dev` | SQLite (`local_demo_rbac.db`) |
| **Docker Compose (Prod-like)** | `cp .env.example .env && docker compose up --build` → `http://localhost:5173` | PostgreSQL 16 (`pgdata` volume) |
| **CLI Assessment Runner** | `PYTHONPATH=backend python -m scripts.run_task --task all --save-traces traces` | Stateless / JSON trace output |
| **GitHub Actions CI/CD** | Automatic on `push` (`main`/`master`/`v*`), `pull_request`, or `workflow_dispatch` | Ephemeral `postgres:16-alpine` + SQLite |
| **Vercel Production Cloud** | https://context-window-app.vercel.app (auto-deploys from `main`) | Neon Postgres (`context-window-db`) |

### 4.2 Real Defects Caught & Resolved During Execution

| Stage | Issue Found | Root Cause | Fix Applied |
| --- | --- | --- | --- |
| Local `tsc` / Docker build | `TS2339: Property 'env' does not exist on type 'ImportMeta'` | Missing Vite client declarations | Added `frontend/src/vite-env.d.ts` |
| GitHub Actions validation | Workflow rejected before running jobs | `env` context used inside `strategy.matrix` | Moved image expression to `steps` using `github.repository` and `matrix.service` |
| GitHub Actions `security-scan` | Broken `.env` check pipeline | `grep -Eq` suppressed stdout before piping to `grep -v` | Changed to `grep -E ... \| grep -qv` |
| GitHub Actions `backend-ci` | `KeyError: 'qualname'` on `alembic upgrade head` | Missing `qualname` in `backend/alembic.ini` logger sections | Added `qualname = sqlalchemy.engine` and `qualname = alembic` |
| Full-stack quality audit | Timeout froze waiting for hung thread | `with ThreadPoolExecutor` calls `shutdown(wait=True)` | Explicit `pool.shutdown(wait=False, cancel_futures=True)` in `finally` |
| Full-stack quality audit | `POST /window/fit` returned `500` on invalid budget | `compute_accounting()` ran outside `try/except` | Moved inside `try` and mapped `InvalidBudgetError` → `400` |
| Full-stack quality audit | `task="all"` dropped `EvictionEvent` rows | Only top-level `eviction_log` was checked | Walked nested task dicts matching `trace_blocks` |
| Full-stack quality audit | `total_turns=300` passed Pydantic then failed step cap | `le=500` mismatched `DEFAULT_MAX_STEPS=250` | Aligned `RunStartRequest.total_turns` to `le=250` |
| Vercel live runtime logs | `UniqueViolation` on concurrent cold start | Two instances ran `create_all()` simultaneously on fresh Neon DB | Added PostgreSQL `pg_advisory_lock(734201)` in `app/main.py` |

---

## 5. Testing Strategy & Coverage

### 5.1 Automated Test Suite (`30` Tests — `pytest`)

| Test File | Count | Scope |
| --- | :---: | --- |
| `backend/tests/test_domain.py` | `16` | Tasks 1–5 (success + failure paths), 4-token framing overhead, atomic pair preservation, honest benchmark label, non-blocking timeout, capped exponential retry, output quarantine, secret redaction (`api_key`, `Bearer`, `AKIA`). |
| `backend/tests/test_rbac.py` | `4` | Salted `scrypt` hashing & constant-time verification, HS256 JWT roundtrip & tamper rejection, expiration rejection, least-privilege `ROLE_PERMISSIONS` matrix. |
| `backend/tests/test_api.py` | `10` | Public health/ready probes, `401` unauthenticated guards, bad login, register escalation protection (`role: "admin"` ignored → `viewer`), `viewer` `403` write blocks, `operator` `403` admin block, `admin` promotion + self-demote `400`, full authenticated conversation/fit/run/export lifecycle, invalid budget `400`, `total_turns=300` `422`, and `task="all"` eviction persistence. |

### 5.2 Additional Verification Gates
- **PostgreSQL 16 Migration Reversibility (CI):** `alembic upgrade head` → `alembic downgrade base` → `alembic upgrade head`.
- **Docker Compose Live E2E Smoke Test (CI):** Validates Compose syntax, boots `db` + `backend` + `frontend` (Nginx), checks `/api/v1/ready`, `/nginx-health`, `/api/` proxy, `401`/`403` RBAC rules, full operator conversation/fit/run flow, and viewer trace export.
- **Secret Hygiene Scan:** `python backend/scripts/secret_scan.py .` checks for OpenAI, Google, AWS, and PEM key patterns.
- **Frontend Build Verification:** `npx tsc --noEmit` + `vite build`.
- **Production Live Smoke Test & Log Scan:** Executed against `https://context-window-app.vercel.app` plus `vercel logs -q level:error --since 5m`.

---

## 6. Results

### 6.1 Captured Assessment Task Results (`--task all --tokenizer deterministic`)

| Task | Key Measured Output | Result |
| --- | --- | --- |
| **Task 1 — Window Accounting** | Ceiling `512`, Reserve `100`, System `28`, Summary `0`, History `31`, Total Reserved `159`, Free `353` | `fits: true` |
| **Task 2 — Sliding Window** | Ceiling `220`, Reserve `60`, Kept `8` msgs (4 atomic pairs), Evicted `16` msgs (8 pairs × `28` tokens freed), Total Reserved `200`, Free `20` | `system_preserved: true`, `fits: true` |
| **Task 3 — Rolling Summary** | Ceiling `260`, Reserve `60`, Summary `83` tokens (`<= 80` content cap + framing/prefix), Evicted `18` msgs, Kept `6` msgs, Total Reserved `249`, Free `11` | `fits: true` |
| **Task 4 — 200-Turn Overflow** | Turns `200`, Calls completed `200`, Total evictions `390`, Max observed usage `393 / 400`, Elapsed `313.66 ms` | **`overflow_errors: 0`**, `stayed_within_ceiling: true` |
| **Task 5 — Quality Delta** | Ceiling `260`, Reserve `60`, Summary cap `100`, Filler turns `18` (5 recall facts) | Truncation `0.0` vs. Summary `1.0` (**`aggregate_delta: +1.0`**) |
| **Guardrails Demo** | Step limit (`2` steps), Timeout (`0.05s`), Transient retry (`Recovered on attempt 3`), Budget rejection (`124 > 50`), Output quarantine (`[CORRUPT_OUTPUT]`) | All 5 guardrails enforced & traced |

#### Task 5 Per-Question Breakdown (`local-deterministic-simulator-v1`)

| Fact | Expected | Truncation Answer (Score) | Rolling Summary Answer (Score) | Delta |
| --- | --- | --- | --- | :---: |
| `PROJECT` | `Orion-7` | `UNKNOWN (not present in current context window)` (`0.0`) | `PROJECT: Orion-7` (`1.0`) | **`+1.0`** |
| `DEADLINE` | `2026-11-30` | `UNKNOWN (not present in current context window)` (`0.0`) | `DEADLINE: 2026-11-30` (`1.0`) | **`+1.0`** |
| `BUDGET` | `$42,500` | `UNKNOWN (not present in current context window)` (`0.0`) | `BUDGET: $42,500` (`1.0`) | **`+1.0`** |
| `OWNER` | `Maya Chen` | `UNKNOWN (not present in current context window)` (`0.0`) | `OWNER: Maya Chen` (`1.0`) | **`+1.0`** |
| `REGION` | `eu-central-1` | `UNKNOWN (not present in current context window)` (`0.0`) | `REGION: eu-central-1` (`1.0`) | **`+1.0`** |

### 6.2 Automated Verification Results

- **Pytest (local):** `30 passed, 1 warning in 3.36s` (0 warnings from application code).
- **Secret scan:** `SECRET SCAN CLEAN: 0 key-like secrets found under context-window-app/`
- **Frontend build:** `TSC OK`, `dist/assets/index-CpS5EM1V.css` (`12.64 kB` / `3.37 kB` gzip), `dist/assets/index-DlOp-k_b.js` (`173.71 kB` / `53.86 kB` gzip) in `765 ms`.
- **GitHub Actions CI/CD ([Run `52238338893`](https://github.com/pavan2002-veeraveni/context-Window-/actions/runs/52238338893)):** All 6 stages **passed** in `1m49s`:
  - `Secret & Hygiene Scan` (`4s`)
  - `Frontend Typecheck & Build` (`20s`)
  - `Backend Tests, Migrations & Assessment` (`28s`)
  - `Docker Build & Full-Stack Smoke Test` (`1m6s`)
  - `Build & Push Images (GHCR)` — `backend` (`26s`) & `frontend` (`30s`)
  - `Deploy Production Stack` (`3s`)
- **Vercel Production (`https://context-window-app.vercel.app`, `dpl_FDpzGYcwDTHhGbR7KBWHX1fmjbZX`):**
  - Build duration: `25s`, Status: `READY`
  - Live `/api/v1/ready`: `{"status": "ready", "database": "connected", "tokenizer": "tiktoken:cl100k_base"}`
  - Live RBAC & E2E smoke test on Neon Postgres: `401` guard, `admin`/`operator`/`viewer` login, `403` guards, conversation → turns → `window/fit` → `task5` (`delta: 1.0`) → trace export (`11` events) all passed.
  - Runtime error log scan (`vercel logs -q level:error --since 5m`): **`0` errors**.

---

## 7. Key Learnings & Future Enhancements

### Learnings
1. Defining a single token-budget invariant and verifying it before every model call eliminates off-by-one overflow bugs.
2. Bounding the rolling summary independently of live history is essential so memo text cannot starve recent turns during long sessions.
3. Testing real PostgreSQL migrations, Docker Compose stacks, and live serverless runtime logs uncovers real production bugs (`alembic.ini` `qualname`, concurrent `create_all()` races, blocking `ThreadPoolExecutor` exits) that unit tests alone miss.

### Recommended Future Enhancements
- Replace `BackgroundTasks` with a durable queue (e.g., Redis/Celery or cloud queue) for long-running external LLM workloads.
- Add optional LLM-backed summarization plug-in (`summarizer_fn`) while keeping existing timeout, quarantine, and hard token-cap guardrails.
- Add refresh tokens, password-change flows, and per-user audit log views.
- Add `DEPLOY_WEBHOOK_URL` secret to the GitHub `production` environment if deploying Docker images to a separate container host alongside Vercel.
- Disable demo seeding (`SEED_DEMO_USERS=false`) or rotate `DEMO_*_PASSWORD` values for sensitive production deployments.
- Upgrade GitHub Actions steps (`checkout`, `setup-python`, `setup-node`, `upload-artifact`, `docker/*`) when newer Node 24-native major releases are adopted to clear runner deprecation notices.
