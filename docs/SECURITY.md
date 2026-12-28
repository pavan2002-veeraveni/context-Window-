# Security & Hygiene — Context Window Manager (Topic 2)

## 1. Security Model Overview

The application follows defense-in-depth practices suitable for a local/containerized API + SPA handling untrusted conversation text and optional external model calls.

| Control Area | Implementation | Location |
| --- | --- | --- |
| **Secret Management** | Environment-only config; zero hardcoded API keys; `.env` gitignored | `backend/app/config.py`, `.gitignore`, `.env.example` |
| **Secret Scanning (CI & Local)** | Scans repository for OpenAI/Google/AWS keys and PEM private keys; blocks tracked `.env` files | `backend/scripts/secret_scan.py`, `.github/workflows/ci-cd.yml` |
| **Trace Secret Redaction** | Recursive key- and regex-based redaction before trace serialization/storage | `backend/app/core/tracer.py` |
| **Input Validation** | Strict Pydantic v2 bounds on strings, integers, enums, and pagination | `backend/app/schemas.py` |
| **Budget & Loop Protection** | Hard token ceiling, `StepLimiter`, finite per-call timeouts, capped transient-only retries | `backend/app/core/context.py`, `guardrails.py` |
| **Output Quarantine** | Rejects non-string, empty, oversized, `\x00`, and `[CORRUPT_OUTPUT]` payloads | `backend/app/core/guardrails.py` |
| **Container Least Privilege** | Backend runs as non-root `appuser` (UID `10001`), multi-stage slim images, `.dockerignore` hygiene | `backend/Dockerfile`, `frontend/Dockerfile` |
| **Browser & Proxy Headers** | Nginx sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy` | `frontend/nginx.conf` |
| **CORS Allowlist** | Explicit `CORS_ORIGINS` list (no wildcard `*`) | `backend/app/main.py`, `config.py` |
| **CI/CD Least Privilege** | Default `contents: read`; `packages: write` scoped strictly to `publish-images` job | `.github/workflows/ci-cd.yml` |

---

## 2. Secret Redaction Details (`tracer.py`)

`redact_secrets()` runs automatically on every `TraceEvent` (`token_accounting` and `metadata`):
- Any dictionary key containing `api_key`, `authorization`, `secret`, `password`, or `token_key` is replaced with `"[REDACTED]"`.
- Any string matching:
  - `(api_key|authorization|bearer|token|secret|password)\s*[:=]\s*[^\s,;"]+`
  - `\bbearer\s+[A-Za-z0-9\-._~+/]+=*`
  - `\bsk-[A-Za-z0-9]{16,}\b`
  - `\bAIza[0-9A-Za-z\-_]{20,}\b`
  - `\bAKIA[0-9A-Z]{16}\b`
  is replaced with `"[REDACTED]"`.

---

## 3. Input & Payload Bounds (`schemas.py`)

| Field | Allowed Bounds |
| --- | --- |
| `title` | `1..200` chars |
| `system_prompt` | `1..10,000` chars |
| `turn.content` | `1..20,000` chars |
| `turn.role` | `"user"` or `"assistant"` |
| `context_ceiling` | `32..128,000` (`64..128,000` for runs) |
| `completion_reserve` | `0..32,000` and strictly `< context_ceiling` |
| `summary_max_tokens` | `10..4,000` |
| `total_turns` | `10..250` |
| List pagination `limit` | `1..100` (`1..500` for traces) |

---

## 4. Production Hardening Checklist

Before exposing this application to the public internet:

- [ ] Replace default `POSTGRES_USER`/`POSTGRES_PASSWORD` with strong rotated secrets stored in a secret manager.
- [ ] Put TLS/HTTPS termination in front of Nginx (e.g., load balancer, Caddy, or Traefik) and enable HSTS.
- [ ] Add authentication/authorization (OIDC/JWT) and tenant isolation on `conversations` and `assessment_runs`.
- [ ] Add rate limiting at the reverse proxy or API gateway (especially if `mode="external"` LLM calls are enabled).
- [ ] Set a strict `Content-Security-Policy` header tailored to the served frontend assets.
- [ ] Restrict `CORS_ORIGINS` to the exact production origin(s).
- [ ] Enable container image vulnerability scanning (e.g., Trivy / GitHub CodeQL) and Dependabot updates in CI.
- [ ] Configure automated PostgreSQL backups and retention policies for `assessment_runs` / `trace_records`.
