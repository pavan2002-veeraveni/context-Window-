# Role-Based Access Control (RBAC) & Authentication

The application enforces role-based authentication across the database, REST API, and frontend SPA using Python standard-library cryptography (`scrypt` salted password hashes + HS256-signed JWT access tokens).

## 1. Role Permission Matrix

| Capability / Endpoint | `admin` | `operator` | `viewer` |
| --- | :---: | :---: | :---: |
| `GET /api/v1/health`, `/ready` | Public | Public | Public |
| `POST /api/v1/auth/login`, `/register` | Public | Public | Public |
| `GET /api/v1/auth/me`, `POST /logout` | ✅ | ✅ | ✅ |
| `GET /api/v1/conversations`, `/{id}` | ✅ | ✅ | ✅ |
| `POST /api/v1/conversations`, `/{id}/turns` | ✅ | ✅ | ❌ `403` |
| `PATCH /api/v1/conversations/{id}/limits` | ✅ | ✅ | ❌ `403` |
| `POST /api/v1/window/fit` | ✅ | ✅ | ❌ `403` |
| `POST /api/v1/runs` | ✅ | ✅ | ❌ `403` |
| `GET /api/v1/runs`, `/{id}`, `/{id}/traces`, `/{id}/export` | ✅ | ✅ | ✅ |
| `GET /api/v1/auth/users` | ✅ | ❌ `403` | ❌ `403` |
| `PATCH /api/v1/auth/users/{id}/role` | ✅ | ❌ `403` | ❌ `403` |

## 2. Seeded Demo Accounts (Dev/Compose Only)

Controlled by `SEED_DEMO_USERS=true` (override passwords via env vars or disable seeding in production):

| Username | Role | Env Password Variable |
| --- | --- | --- |
| `admin` | `admin` | `DEMO_ADMIN_PASSWORD` (default `Admin@1234`) |
| `operator` | `operator` | `DEMO_OPERATOR_PASSWORD` (default `Operator@1234`) |
| `viewer` | `viewer` | `DEMO_VIEWER_PASSWORD` (default `Viewer@1234`) |

## 3. Security Properties

- **Password storage:** `scrypt$<16-byte-random-salt-hex>$<digest-hex>` (`n=16384, r=8, p=1`), verified with `hmac.compare_digest`. `password_hash` is never serialized by any API endpoint.
- **Tokens:** HS256-signed compact JWTs carrying `sub`, `username`, `role`, `iat`, `exp` (default TTL `AUTH_TOKEN_TTL_SECONDS=28800`).
- **Signing key:** Read from `AUTH_SECRET_KEY`. If unset locally, generates an ephemeral per-process secret (`secrets.token_urlsafe(32)`); always set `AUTH_SECRET_KEY` in production.
- **Least-privilege registration:** `POST /api/v1/auth/register` always creates a `viewer` account regardless of extra client fields.
- **Self-lockout guard:** Admins cannot demote or deactivate their own account (`400 Bad Request`).
- **Audit trail:** `conversations.created_by` and `assessment_runs.created_by` record the creator's `users.id` (`ON DELETE SET NULL`).
- **Database migration:** `backend/alembic/versions/0002_add_users_and_rbac.py` adds `users` and `created_by` columns cleanly on PostgreSQL 16.
