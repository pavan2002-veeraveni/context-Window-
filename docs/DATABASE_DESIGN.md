# Database Design — Context Window Manager (Topic 2)

## 1. Database Strategy

| Environment | Engine | Driver | Schema Provisioning |
| --- | --- | --- | --- |
| **Docker Compose / Production** | PostgreSQL 16 (`postgres:16-alpine`) | `psycopg[binary]` (`postgresql+psycopg://`) | Alembic migration (`alembic upgrade head`) executed automatically by `backend/Dockerfile` |
| **Local Demo / Fast Tests** | SQLite 3 | Built-in `sqlite3` (`sqlite:///./local_demo.db`) | SQLAlchemy `Base.metadata.create_all()` in `app/main.py` startup hook |

All ORM models live in `backend/app/models.py`, inherit from `Base` (`DeclarativeBase`), and use UUIDv4 strings (`String(36)`) as primary keys for cross-dialect portability between PostgreSQL and SQLite.

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    conversations ||--o{ turns : "contains ordered"
    assessment_runs ||--o{ eviction_events : "logs"
    assessment_runs ||--o{ trace_records : "emits"

    conversations {
        varchar_36 id PK
        varchar_200 title
        text system_prompt
        text rolling_summary
        integer context_ceiling
        integer completion_reserve
        integer summary_max_tokens
        timestamptz created_at
        timestamptz updated_at
    }
    turns {
        varchar_36 id PK
        varchar_36 conversation_id FK
        integer sequence_no
        varchar_32 role
        text content
        integer token_count
        timestamptz created_at
    }
    assessment_runs {
        varchar_36 id PK
        varchar_64 task_name
        varchar_32 status
        varchar_64 tokenizer_name
        json config_json
        json result_json
        text error_message
        timestamptz created_at
        timestamptz completed_at
    }
    eviction_events {
        varchar_36 id PK
        varchar_36 run_id FK
        integer turn_index
        json roles_json
        integer tokens_freed
        text reason
        timestamptz created_at
    }
    trace_records {
        varchar_36 id PK
        varchar_36 run_id FK
        varchar_64 operation
        integer attempt
        varchar_64 outcome
        varchar_64 failure_category
        integer duration_ms
        json payload_json
        timestamptz created_at
    }
```

---

## 3. Table Specifications

### 3.1 `conversations`
Stores persistent conversation metadata, budget configuration, and the latest rolling summary memo.

| Column | Type | Nullable | Default | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | NO | UUIDv4 | Primary key |
| `title` | `VARCHAR(200)` | NO | — | Display title |
| `system_prompt` | `TEXT` | NO | — | Immutable protected prompt |
| `rolling_summary` | `TEXT` | NO | `""` | Updated when `/window/fit` runs with `use_rolling_summary=true` |
| `context_ceiling` | `INTEGER` | NO | `400` | Hard token ceiling |
| `completion_reserve` | `INTEGER` | NO | `80` | Reserved output tokens |
| `summary_max_tokens` | `INTEGER` | NO | `100` | Max rolling memo tokens |
| `created_at` | `TIMESTAMPTZ` | NO | UTC now | Creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | NO | UTC now | Auto-updated on ORM modification (`onupdate`) |

**ORM Relationship:** `turns` — ordered by `Turn.sequence_no`, `cascade="all, delete-orphan"`.

---

### 3.2 `turns`
Stores individual ordered `user` and `assistant` messages belonging to a conversation.

| Column | Type | Nullable | Default | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | NO | UUIDv4 | Primary key |
| `conversation_id` | `VARCHAR(36)` | NO | — | FK → `conversations.id` (`ON DELETE CASCADE`), **Indexed** (`ix_turns_conversation_id`) |
| `sequence_no` | `INTEGER` | NO | — | 1-based monotonic order assigned on insert |
| `role` | `VARCHAR(32)` | NO | — | `"user"` or `"assistant"` |
| `content` | `TEXT` | NO | — | Message text (validated 1–20,000 chars at API layer) |
| `token_count` | `INTEGER` | NO | `0` | Pre-computed via active `Tokenizer.count_message()` |
| `created_at` | `TIMESTAMPTZ` | NO | UTC now | Creation timestamp |

---

### 3.3 `assessment_runs`
Tracks asynchronous background runs for Tasks 1–5, guardrails demo, and `all`.

| Column | Type | Nullable | Default | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | NO | UUIDv4 | Primary key |
| `task_name` | `VARCHAR(64)` | NO | — | **Indexed** (`ix_assessment_runs_task_name`); `task1`–`task5`, `guardrails`, or `all` |
| `status` | `VARCHAR(32)` | NO | `"queued"` | Lifecycle: `queued` → `running` → `completed` / `failed` |
| `tokenizer_name` | `VARCHAR(64)` | NO | — | Explicit tokenizer recorded at run creation |
| `config_json` | `JSON` | NO | `{}` | Validated `RunStartRequest` snapshot |
| `result_json` | `JSON` | NO | `{}` | Full task output dictionary |
| `error_message` | `TEXT` | YES | `NULL` | Populated only if `status="failed"` |
| `created_at` | `TIMESTAMPTZ` | NO | UTC now | Enqueue timestamp |
| `completed_at` | `TIMESTAMPTZ` | YES | `NULL` | Completion or failure timestamp |

**ORM Relationships:** `evictions` and `traces`, both `cascade="all, delete-orphan"`.

---

### 3.4 `eviction_events`
Stores normalized eviction decisions produced by assessment runs (e.g., `task2`).

| Column | Type | Nullable | Default | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | NO | UUIDv4 | Primary key |
| `run_id` | `VARCHAR(36)` | NO | — | FK → `assessment_runs.id` (`ON DELETE CASCADE`), **Indexed** (`ix_eviction_events_run_id`) |
| `turn_index` | `INTEGER` | NO | — | 0-based index of the evicted atomic turn unit |
| `roles_json` | `JSON` | NO | `[]` | Roles in the evicted unit (e.g. `["user", "assistant"]`) |
| `tokens_freed` | `INTEGER` | NO | — | Total tokens reclaimed (including framing overhead) |
| `reason` | `TEXT` | NO | — | Human-readable reason referencing ceiling and reserve |
| `created_at` | `TIMESTAMPTZ` | NO | UTC now | Timestamp |

---

### 3.5 `trace_records`
Stores secret-redacted structured trace events for inspection and export.

| Column | Type | Nullable | Default | Constraints / Notes |
| --- | --- | --- | --- | --- |
| `id` | `VARCHAR(36)` | NO | UUIDv4 | Primary key |
| `run_id` | `VARCHAR(36)` | NO | — | FK → `assessment_runs.id` (`ON DELETE CASCADE`), **Indexed** (`ix_trace_records_run_id`) |
| `operation` | `VARCHAR(64)` | NO | — | e.g. `window_accounting`, `rolling_summarizer`, `local_model_call` |
| `attempt` | `INTEGER` | NO | `1` | 1-based retry attempt number |
| `outcome` | `VARCHAR(64)` | NO | — | `success`, `fits`, `retrying`, `timeout`, `quarantined`, `stopped_step_limit`, etc. |
| `failure_category` | `VARCHAR(64)` | YES | `NULL` | Error category from `errors.py` on failure paths |
| `duration_ms` | `INTEGER` | NO | `0` | Integer duration (full float precision retained in `payload_json`) |
| `payload_json` | `JSON` | NO | `{}` | Redacted `TraceEvent.to_dict()` payload |
| `created_at` | `TIMESTAMPTZ` | NO | UTC now | Insert timestamp |

---

## 4. Key Query Patterns & Indexes

| Query | Table(s) | Index Used |
| --- | --- | --- |
| List recent conversations with turns | `conversations` + `selectinload(turns)` | `ix_turns_conversation_id` |
| Load single conversation for `/window/fit` | `conversations` + `turns` | PK + `ix_turns_conversation_id` |
| Poll assessment runs newest-first | `assessment_runs` | Scan ordered by `created_at DESC` (bounded `limit <= 100`) |
| List traces for a run | `trace_records` | `ix_trace_records_run_id` |
| Export full run trace | `trace_records` | `ix_trace_records_run_id` |

> **Recommended future indexes for large scale:** Add B-tree indexes on `conversations(updated_at DESC)`, `assessment_runs(created_at DESC)`, and composite `(run_id, created_at)` on `trace_records` if table sizes exceed tens of thousands of rows.

---

## 5. JSON Payload Examples

### `assessment_runs.config_json`
```json
{
  "task": "task4",
  "context_ceiling": 400,
  "completion_reserve": 80,
  "summary_max_tokens": 100,
  "total_turns": 200
}
```

### `trace_records.payload_json`
```json
{
  "timestamp_utc": "2026-12-28T05:30:00.123456+00:00",
  "run_id": "task4-a1b2c3d4",
  "operation": "local_model_call",
  "attempt": 1,
  "timeout_s": 5.0,
  "duration_ms": 0.412,
  "token_accounting": {
    "tokenizer": "tiktoken:cl100k_base",
    "context_ceiling": 400,
    "completion_reserve": 80,
    "system_tokens": 28,
    "summary_tokens": 74,
    "history_tokens": 212,
    "input_tokens": 314,
    "total_reserved_usage": 394,
    "free_tokens": 6,
    "fits": true
  },
  "outcome": "success",
  "failure_category": null,
  "metadata": {}
}
```

---

## 6. Alembic Migrations

- **Config:** [backend/alembic.ini](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/backend/alembic.ini)
- **Env script:** [backend/alembic/env.py](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/backend/alembic/env.py) (overrides `sqlalchemy.url` whenever `DATABASE_URL` is present in the environment)
- **Initial revision:** `0001_initial_schema` ([0001_initial_schema.py](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/backend/alembic/versions/0001_initial_schema.py))

### Common Commands (run inside `backend/`)

```bash
# Apply latest migrations
alembic upgrade head

# Roll back completely
alembic downgrade base

# Inspect current revision
alembic current

# Verify reversibility (matches CI)
alembic upgrade head && alembic downgrade base && alembic upgrade head

# Generate a new migration after editing app/models.py
alembic revision --autogenerate -m "describe_change"
```

### Operational Notes
- **Data Volume:** `docker-compose.yml` mounts named volume `pgdata:/var/lib/postgresql/data` so database state persists across container restarts. Running `docker compose down -v` wipes the volume.
- **Concurrency Note:** `append_turn` computes `next_seq = len(conv.turns) + 1`. Under concurrent writes to the same conversation, adding a unique constraint on `(conversation_id, sequence_no)` and computing `MAX(sequence_no) + 1` inside a transaction is recommended.
- **Retention:** For long-running deployments, periodically prune old `assessment_runs` (cascading deletes automatically clean `eviction_events` and `trace_records`).
