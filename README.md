# Context Window Full Stack Application (Topic 2)

Runnable full stack application implementing **Topic 2 — Implement Context Window in Code** (window accounting, oldest-first sliding eviction, rolling summaries, 200-turn overflow testing, and measured truncation vs. summarisation quality comparison).

## Architecture & Data Flow

- **Frontend (`frontend/`):** React 18 + TypeScript + Vite SPA with 5 tabs (`Overview`, `Windowing`, `Assessment Runs`, `Quality Comparison`, `Traces`). All authoritative token accounting and windowing decisions are computed on the backend.
- **Backend (`backend/`):** Python 3.11+ + FastAPI + Pydantic v2. Core domain logic lives in pure Python modules (`app/core/`) independent of HTTP routes. Long-running assessment tasks execute in background workers with persisted status and trace records.
- **Database:** PostgreSQL 16 (canonical schema via SQLAlchemy 2 + Alembic migrations in `backend/alembic/`). Supports lightweight SQLite mode for local no-container demos (`DATABASE_URL=sqlite:///./demo.db`).
- **Tokenizer & Local Mode:** Uses an explicit `Tokenizer` interface (`tiktoken:cl100k_base` when installed, or `deterministic-local-word-v1` offline) with consistent 4-token per-message framing overhead. Defaults to a deterministic local simulator (`local-deterministic-simulator-v1`) so all 5 tasks and tests run offline without API keys.
- **Stretch Goal (Topic 1 Agent Loop):** No Topic 1 agent-loop source was present in the repository; the core context manager (`app/core/context.py` and `app/core/summarizer.py`) exposes clean, framework-agnostic functions ready for adapter integration if Topic 1 code is added later.

## Full-Stack Documentation & CI/CD

- **Documentation Index:** [docs/README.md](docs/README.md) — separate focused documents:
  - [docs/PROJECT_REPORT.md](docs/PROJECT_REPORT.md) — end-to-end report: planning, implementation, execution, tests, and results
  - [docs/RBAC_AND_AUTH.md](docs/RBAC_AND_AUTH.md) — role-based login system (`admin`, `operator`, `viewer`), `scrypt` + HS256 JWT design
  - [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md) — architecture, Mermaid diagrams, decisions, failure modes
  - [docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md) — backend domain modules, background service, frontend SPA, extension points
  - [docs/DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) — ER diagram, 5-table schema spec, indexes, JSON payloads, Alembic migrations
  - [docs/API_REFERENCE.md](docs/API_REFERENCE.md) — complete `/api/v1` contract, validation bounds, status codes, `curl` examples
  - [docs/TESTING_AND_GUARDRAILS.md](docs/TESTING_AND_GUARDRAILS.md) — 18-test matrix, Task 5 rubric, saved traces, CLI runner, secret scan
  - [docs/DEPLOYMENT_AND_CICD.md](docs/DEPLOYMENT_AND_CICD.md) — local dev, Docker/Compose, Nginx, env vars, CI/CD workflow, troubleshooting
  - [docs/SECURITY.md](docs/SECURITY.md) — secret redaction, input bounds, container hardening, production checklist
  - [docs/FULL_STACK_GUIDE.md](docs/FULL_STACK_GUIDE.md) — consolidated single-page guide
- **CI/CD Workflow:** [.github/workflows/ci-cd.yml](.github/workflows/ci-cd.yml) — single full-stack GitHub Actions pipeline (secret scan, PostgreSQL 16 migration checks, backend tests & tasks, frontend typecheck/build, Docker Compose E2E smoke test, GHCR image publish, production deploy gate).
- **Containers:** [backend/Dockerfile](backend/Dockerfile) (multi-stage Python 3.12, non-root, auto Alembic migration), [frontend/Dockerfile](frontend/Dockerfile) (multi-stage Node 20 / Nginx 1.27 with `/api/` proxy), and [docker-compose.yml](docker-compose.yml).

## Quick Start

### 1. Start the Full Stack App (One Command)

```bash
cp .env.example .env
docker compose up --build
```

- Frontend: `http://localhost:5173`
- Backend API & OpenAPI Docs: `http://localhost:8000/docs`

### 2. Local Development (Without Docker)

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
DATABASE_URL=sqlite:///./local_demo.db uvicorn app.main:app --reload --port 8000

# Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

### 3. Run the Full Assessment Suite (One Command)

```bash
PYTHONPATH=backend python -m scripts.run_task --task all --save-traces traces
```

Run individual tasks:

```bash
PYTHONPATH=backend python -m scripts.run_task --task 1
PYTHONPATH=backend python -m scripts.run_task --task 2
PYTHONPATH=backend python -m scripts.run_task --task 3
PYTHONPATH=backend python -m scripts.run_task --task 4 --save-traces traces
PYTHONPATH=backend python -m scripts.run_task --task 5 --save-traces traces
PYTHONPATH=backend python -m scripts.run_task --task guardrails --save-traces traces
```

## REST API Overview (`/api/v1`)

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health`, `/api/v1/ready` | Liveness and DB/tokenizer readiness |
| `POST` / `GET` | `/api/v1/conversations` | Create or list persisted conversations |
| `POST` | `/api/v1/conversations/{id}/turns` | Append validated user/assistant turn |
| `POST` | `/api/v1/window/fit` | Compute backend accounting, sliding eviction, and rolling summary |
| `POST` / `GET` | `/api/v1/runs` | Start or list background assessment runs (`task1`–`task5`, `guardrails`, `all`) |
| `GET` | `/api/v1/runs/{id}/traces` | Inspect structured trace events |
| `GET` | `/api/v1/runs/{id}/export` | Download structured trace JSON |

## Automated Tests & Captured Output

```bash
PYTHONPATH=backend pytest backend/tests -v
```

Captured domain test output:

```text
test_guardrails_demo_runner (test_domain.TestGuardrailsAndTracing) ... ok
test_output_quarantine_and_secret_redaction (test_domain.TestGuardrailsAndTracing) ... ok
test_retry_exponential_backoff_capped (test_domain.TestGuardrailsAndTracing) ... ok
test_timeout_fires_and_is_traced (test_domain.TestGuardrailsAndTracing) ... ok
test_accounting_failure_invalid_limits (test_domain.TestTask1WindowAccounting) ... ok
test_accounting_success_fits (test_domain.TestTask1WindowAccounting) ... ok
test_sliding_window_evicts_oldest_and_preserves_system (test_domain.TestTask2SlidingWindow) ... ok
test_sliding_window_failure_impossible_budget (test_domain.TestTask2SlidingWindow) ... ok
test_rolling_summary_failure_invalid_budget (test_domain.TestTask3RollingSummary) ... ok
test_rolling_summary_failure_quarantines_corrupt_output (test_domain.TestTask3RollingSummary) ... ok
test_rolling_summary_reinjected_and_bounded (test_domain.TestTask3RollingSummary) ... ok
test_200_turns_zero_overflow_errors (test_domain.TestTask4Overflow200Turns) ... ok
test_overflow_failure_step_limit_enforced (test_domain.TestTask4Overflow200Turns) ... ok
test_quality_delta_failure_invalid_ceiling (test_domain.TestTask5QualityDelta) ... ok
test_quality_delta_summary_outperforms_truncation (test_domain.TestTask5QualityDelta) ... ok

----------------------------------------------------------------------
Ran 15 tests in 0.966s

OK
```

## Secret Hygiene Scan

```bash
python backend/scripts/secret_scan.py .
```

Captured output:

```text
SECRET SCAN CLEAN: 0 key-like secrets found under context-window-app/
```

## Saved Structured Traces (`traces/`)

- `traces/task4_overflow_200_turns.json` — 200-turn overflow run proving 0 overflow errors and bounded rolling summaries.
- `traces/task5_quality_delta.json` — 5-question recall benchmark comparing truncation vs. rolling summary.
- `traces/guardrails_error_paths.json` — Step-limit termination, per-call timeout firing, capped exponential retry, budget rejection, and output quarantine.

## Reflection (~300 words)

Implementing a context window manager in production-style code reveals that token budgeting is less about counting words and more about enforcing strict invariants at every boundary. Defining the hard ceiling once—`input_tokens + completion_reserve <= context_ceiling`—and enforcing it before every model call eliminated a whole class of off-by-one overflow bugs. Treating user/assistant pairs as atomic turns during oldest-first sliding eviction prevented broken half-turns from confusing downstream context, while explicitly protecting the primary system prompt guaranteed that core instructions were never silently dropped.

The rolling summary mechanism highlighted an important trade-off: re-injecting a summary consumes tokens that would otherwise hold recent turns. Without a hard token cap on the summary itself, the memo can gradually crowd out live conversation history. Bounding the summary budget and re-running the sliding-window fit after each summary update ensured that the combined system prompt, rolling memo, kept history, and completion reserve always respected the ceiling. In the 200-turn overflow test, this design sustained continuous evictions with zero context-length errors.

Measuring quality delta across five predefined recall questions made the value of rolling summaries concrete. Under pure truncation, early facts (`PROJECT`, `DEADLINE`, `BUDGET`, `OWNER`, `REGION`) were completely lost once filler turns pushed them past the ceiling. Folding evicted turns into a compact memo preserved those facts and produced a measurable positive recall delta in our deterministic local benchmark. Labeling these results honestly as local simulated benchmarks—rather than external LLM quality claims—keeps the evaluation transparent.

Finally, building guardrails directly into the execution path (hard step caps, finite per-call timeouts, capped exponential retries for transient errors only, output validation with quarantine, and secret-redacted JSON traces) turned failure modes into observable, testable behavior rather than silent crashes.
