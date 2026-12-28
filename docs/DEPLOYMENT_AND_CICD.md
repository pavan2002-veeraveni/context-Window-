# Deployment & CI/CD — Context Window Manager (Topic 2)

## 1. Local Development (No Docker)

### Backend (SQLite Demo Mode)
```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
DATABASE_URL=sqlite:///./local_demo.db uvicorn app.main:app --reload --port 8000
```

Windows PowerShell:
```powershell
$env:DATABASE_URL="sqlite:///./local_demo.db"
python -m uvicorn app.main:app --reload --port 8000
```

### Frontend (Vite Dev Server)
```bash
cd frontend
npm install
npm run dev
```

- Frontend URL: `http://localhost:5173`
- Backend API & Swagger Docs: `http://localhost:8000/docs`
- Readiness probe: `http://localhost:8000/api/v1/ready`

---

## 2. Container Architecture (Docker & Compose)

### 2.1 Backend Container ([backend/Dockerfile](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/backend/Dockerfile))
- **Stage `builder`:** `python:3.12-slim` creates `/opt/venv` and installs pinned packages from `requirements.txt`.
- **Stage `runtime`:** Copies `/opt/venv`, `alembic.ini`, `alembic/`, `app/`, and `scripts/`. Runs as non-root `appuser` (UID `10001`).
- **Auto-migration:** Entrypoint runs `alembic upgrade head` automatically when `DATABASE_URL` begins with `postgresql`, then `exec uvicorn app.main:app --host 0.0.0.0 --port 8000` (clean PID 1 signal handling).
- **Healthcheck:** Polls `http://127.0.0.1:8000/api/v1/health` every 15s.

### 2.2 Frontend Container ([frontend/Dockerfile](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/frontend/Dockerfile) + [frontend/nginx.conf](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/frontend/nginx.conf))
- **Stage `deps`:** Installs Node packages (`npm ci` when `package-lock.json` exists).
- **Target `development`:** Runs Vite dev server with hot reload on port `5173`.
- **Target `builder`:** Compiles static SPA bundle with `ARG VITE_API_BASE_URL=/api/v1`.
- **Target `production`:** `nginx:1.27-alpine` serving `/app/dist` with:
  - SPA fallback routing (`try_files $uri $uri/ /index.html;`)
  - Reverse proxy `/api/` → `http://backend:8000/api/` (`60s` read timeout, `10s` connect timeout)
  - Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`)
  - Gzip compression and 30-day immutable caching for `/assets/`
  - `/nginx-health` liveness endpoint (`200 ok`)

### 2.3 Docker Compose ([docker-compose.yml](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/docker-compose.yml))

Boot order enforced via healthchecks:
`db` (`pg_isready`, persistent `pgdata` volume) → `backend` (`/api/v1/ready`) → `frontend` (`target: production`, mapped `5173:80`, `/nginx-health`).

```bash
# Start full containerized stack
cp .env.example .env
docker compose up --build

# View status and logs
docker compose ps
docker compose logs -f backend

# Stop and remove containers + DB volume
docker compose down -v

# Build frontend dev target standalone
docker build --target development -t context-window-frontend:dev ./frontend
```

---

## 3. Environment Variables

Copy [.env.example](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/.env.example) to `.env`. Never commit `.env`.

| Variable | Default | Purpose |
| --- | --- | --- |
| `POSTGRES_USER` | `postgres` | PostgreSQL username |
| `POSTGRES_PASSWORD` | `postgres` | PostgreSQL password (change outside local dev) |
| `POSTGRES_DB` | `context_window` | PostgreSQL database name |
| `DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:5432/context_window` | SQLAlchemy connection string |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed browser origins (comma-separated) |
| `TOKENIZER_KIND` | `auto` | `auto`, `tiktoken`, or `deterministic` |
| `DEFAULT_CONTEXT_CEILING` | `400` | Default ceiling for runs |
| `DEFAULT_COMPLETION_RESERVE` | `80` | Default output token reserve |
| `DEFAULT_SUMMARY_MAX_TOKENS` | `100` | Default rolling summary cap |
| `DEFAULT_MAX_STEPS` | `250` | Default `StepLimiter` cap |
| `DEFAULT_TIMEOUT_S` | `5.0` | Default per-call timeout (seconds) |
| `DEFAULT_MAX_RETRIES` | `3` | Default retry attempts for transient errors |
| `PROVIDER_API_KEY` | *(empty)* | Optional external LLM API key |
| `PROVIDER_API_URL` | *(empty)* | Optional external OpenAI-compatible URL |
| `PROVIDER_MODEL` | `gpt-4o-mini` | Model name for external mode |
| `VITE_API_BASE_URL` | `/api/v1` (Docker prod) / `http://localhost:8000/api/v1` (local dev) | Build-time API base URL baked into frontend bundle |

---

## 4. Single Full-Stack CI/CD Pipeline

Workflow file: [.github/workflows/ci-cd.yml](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/.github/workflows/ci-cd.yml)

**Triggers:** `push` (`main`, `master`, tags `v*`), `pull_request` (`main`, `master`), and manual `workflow_dispatch`.

```mermaid
flowchart LR
    T["Push / PR / Tag / Manual"] --> S["1. security-scan"]
    T --> B["2. backend-ci"]
    T --> F["3. frontend-ci"]
    S --> D["4. docker-smoke-test"]
    B --> D
    F --> D
    D -->|"push/tag/manual"| P["5. publish-images (GHCR)"]
    P -->|"main/master/v*"| R["6. deploy (production gate)"]
```

| Job | Dependencies | What It Validates / Produces |
| --- | --- | --- |
| `security-scan` | — | Verifies no `.env` secret files are tracked and runs `backend/scripts/secret_scan.py`. |
| `backend-ci` | — | Spins up `postgres:16-alpine`; validates Alembic `upgrade -> downgrade -> upgrade` + DB check; runs `pytest backend/tests -v`; runs `--task all --save-traces ci-traces`; uploads `assessment-traces` artifact (14d). |
| `frontend-ci` | — | Runs `npm ci`, `npx tsc --noEmit`, `npm run build` (`VITE_API_BASE_URL=/api/v1`); uploads `frontend-dist` artifact (7d). |
| `docker-smoke-test` | `security-scan`, `backend-ci`, `frontend-ci` | Validates `docker compose config --quiet`; runs `docker compose up -d --build`; waits for `/api/v1/ready`; verifies `/nginx-health` and `/api/` proxy; executes Python E2E smoke test (`conversations` → `turns` → `window/fit` → `task5` → trace export); dumps logs on failure; always runs `docker compose down -v --remove-orphans`. |
| `publish-images` | `docker-smoke-test` | Non-PR only. Builds and pushes `backend` (`runtime`) and `frontend` (`production`) images to `ghcr.io` with branch, semver, SHA, and `latest` tags using GHA Buildx cache. |
| `deploy` | `publish-images` | Runs on `push` to `main`/`master` or `v*` tags inside the `production` GitHub Environment. POSTs image tags to `secrets.DEPLOY_WEBHOOK_URL` when configured. |

### First-Time GitHub Setup Checklist
1. Initialize Git at `context-window-app/context-window-app/` so `.github/workflows/ci-cd.yml` sits at repo root.
2. Push to GitHub and verify Actions is enabled with `packages: write` permission for GHCR pushes.
3. Create a **`production`** GitHub Environment under *Settings → Environments* (optionally with required reviewers).
4. Add secret `DEPLOY_WEBHOOK_URL` to automatically trigger rollouts on publish.

---

## 5. Troubleshooting

| Issue | Likely Cause | Resolution |
| --- | --- | --- |
| `failed to connect to the docker API` | Docker Desktop is not running | Start Docker Desktop and wait until the engine icon reports running. |
| `relation "conversations" does not exist` | PostgreSQL started without migrations | Ensure `DATABASE_URL` starts with `postgresql` (auto-runs Alembic) or run `alembic upgrade head` in `backend/`. |
| `Backend Unavailable` banner in UI | Backend down or CORS mismatch | Verify port `8000` is listening, check `CORS_ORIGINS`, and click **Refresh**. |
| `422` on `/api/v1/window/fit` | System prompt + summary + reserve exceeds ceiling | Raise `context_ceiling` or lower `completion_reserve` / `summary_max_tokens`. |
| `tsc` fails on `ImportMeta.env` | Missing Vite client declarations | Ensure [frontend/src/vite-env.d.ts](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/frontend/src/vite-env.d.ts) exists with `/// <reference types="vite/client" />`. |
| `npm ci` fails in CI | Stale `package-lock.json` | Run `npm install` in `frontend/` and commit the updated lockfile. |
