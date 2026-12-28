# Documentation Index — Context Window Manager (Topic 2)

Welcome to the documentation suite for the **Context Window Full-Stack Application**. Each concern is separated into a focused document for easy navigation.

## Documents

| Document | Focus |
| --- | --- |
| [SYSTEM_DESIGN.md](SYSTEM_DESIGN.md) | High-level architecture, component boundaries, data flows, design decisions, trade-offs, and failure handling. |
| [IMPLEMENTATION.md](IMPLEMENTATION.md) | Module-by-module backend and frontend implementation details, algorithms, invariants, and extension points. |
| [DATABASE_DESIGN.md](DATABASE_DESIGN.md) | ER diagram, table-by-table schema specification, indexes, JSON payloads, Alembic migrations, and DB modes. |
| [API_REFERENCE.md](API_REFERENCE.md) | Full `/api/v1` REST contract, Pydantic validation rules, status codes, and example `curl` requests. |
| [TESTING_AND_GUARDRAILS.md](TESTING_AND_GUARDRAILS.md) | Unit/API test matrix, Task 1–5 assessment suite, Task 5 rubric, guardrail verification, traces, and CLI usage. |
| [DEPLOYMENT_AND_CICD.md](DEPLOYMENT_AND_CICD.md) | Local dev, Docker/Compose container architecture, Nginx proxy, environment variables, CI/CD pipeline, and troubleshooting. |
| [SECURITY.md](SECURITY.md) | Security architecture, secret hygiene & redaction, input/output validation, container hardening, and production checklist. |
| [RBAC_AND_AUTH.md](RBAC_AND_AUTH.md) | Role-based login system, permission matrix (`admin`, `operator`, `viewer`), `scrypt` + HS256 JWT design, demo accounts, and migration `0002`. |
| [PROJECT_REPORT.md](PROJECT_REPORT.md) | Complete end-to-end project report covering planning, implementation, execution, 30 tests, and captured benchmark/deployment results. |
| [FULL_STACK_GUIDE.md](FULL_STACK_GUIDE.md) | Consolidated single-page overview combining the key sections above. |

## Recommended Reading Order

- **New engineer onboarding:** `SYSTEM_DESIGN.md` → `IMPLEMENTATION.md` → `DATABASE_DESIGN.md`
- **Frontend / API integration:** `API_REFERENCE.md` → `IMPLEMENTATION.md`
- **DevOps / Release engineering:** `DEPLOYMENT_AND_CICD.md` → `SECURITY.md`
- **QA / Evaluation reviewers:** `TESTING_AND_GUARDRAILS.md` → `API_REFERENCE.md`
