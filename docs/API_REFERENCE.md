# API Reference — Context Window Manager (`/api/v1`)

All REST endpoints are versioned under `/api/v1` and implemented in [backend/app/api/v1.py](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/backend/app/api/v1.py) with Pydantic v2 schemas in [backend/app/schemas.py](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/backend/app/schemas.py).

- **Local direct backend base URL:** `http://localhost:8000/api/v1`
- **Docker / Nginx proxied base URL:** `http://localhost:5173/api/v1`
- **Interactive OpenAPI (Swagger UI):** `http://localhost:8000/docs`

---

## 1. Error Format

Standard FastAPI JSON error envelope:

```json
{ "detail": "Human-readable error message" }
```

| Status | Meaning |
| --- | --- |
| `400` | Domain budget validation failure (`validate_limits`) |
| `404` | Conversation or assessment run not found |
| `422` | Pydantic schema validation failure or `ContextBudgetExceededError` / `OutputValidationError` during window fit |
| `503` | Database readiness check failed (`/api/v1/ready`) |

---

## 2. Health & Readiness

### `GET /api/v1/health`
Lightweight liveness probe (used by container `HEALTHCHECK`).

**Response (`200 OK`):**
```json
{ "status": "ok", "service": "context-window-backend" }
```

### `GET /api/v1/ready`
Verifies database connectivity (`SELECT 1`) and resolves the active tokenizer.

**Response (`200 OK`):**
```json
{
  "status": "ready",
  "database": "connected",
  "tokenizer": "tiktoken:cl100k_base"
}
```
Returns `503 Service Unavailable` when the database is unreachable.

---

## 3. Conversations & Turns

### `POST /api/v1/conversations`
Creates a new persisted conversation.

**Request Body:**
| Field | Type | Required | Constraints / Default |
| --- | --- | --- | --- |
| `title` | `string` | Yes | `1..200` chars |
| `system_prompt` | `string` | No | `1..10,000` chars; defaults to precise technical assistant prompt |
| `context_ceiling` | `integer` | No | `32..128,000`; default `400` |
| `completion_reserve` | `integer` | No | `0..32,000`; default `80`; must be `< context_ceiling` |
| `summary_max_tokens` | `integer` | No | `10..4,000`; default `100` |

**Response (`201 Created`):** `ConversationOut` object (includes empty `turns: []` and `rolling_summary: ""`).

```bash
curl -sS -X POST http://localhost:8000/api/v1/conversations \
  -H "Content-Type: application/json" \
  -d '{"title":"Release Planning","context_ceiling":320,"completion_reserve":80,"summary_max_tokens":90}'
```

### `GET /api/v1/conversations`
Lists conversations ordered by `updated_at DESC` with their turns eagerly loaded.

**Query Params:** `limit` (`1..100`, default `25`), `offset` (`>= 0`, default `0`).

**Response (`200 OK`):** `ConversationOut[]`.

### `GET /api/v1/conversations/{conversation_id}`
Retrieves a single conversation and its ordered `turns`.

**Response (`200 OK`):** `ConversationOut` | `404 Not Found`.

### `PATCH /api/v1/conversations/{conversation_id}/limits`
Updates `context_ceiling`, `completion_reserve`, and `summary_max_tokens`.

**Request Body:**
```json
{
  "context_ceiling": 512,
  "completion_reserve": 100,
  "summary_max_tokens": 120
}
```
**Response (`200 OK`):** Updated `ConversationOut` | `400` / `404` / `422`.

### `POST /api/v1/conversations/{conversation_id}/turns`
Appends a validated turn and computes `token_count` using the active backend tokenizer.

**Request Body:**
| Field | Type | Required | Constraints |
| --- | --- | --- | --- |
| `role` | `"user" \| "assistant"` | Yes | Literal enum |
| `content` | `string` | Yes | `1..20,000` chars |

**Response (`201 Created`):**
```json
{
  "id": "uuid",
  "sequence_no": 1,
  "role": "user",
  "content": "PROJECT: Orion-7. DEADLINE: 2026-11-30.",
  "token_count": 15,
  "created_at": "2026-12-28T05:30:00Z"
}
```

---

## 4. Context Window Fitting

### `POST /api/v1/window/fit`
Executes authoritative backend token accounting and sliding-window eviction, optionally updating and persisting the conversation's `rolling_summary`.

**Request Body:**
| Field | Type | Required | Default / Constraints |
| --- | --- | --- | --- |
| `conversation_id` | `string` | Yes | Existing conversation UUID |
| `use_rolling_summary` | `boolean` | No | `true` |
| `context_ceiling` | `integer \| null` | No | Overrides conversation default (`32..128,000`) |
| `completion_reserve` | `integer \| null` | No | Overrides conversation default (`0..32,000`) |
| `summary_max_tokens` | `integer \| null` | No | Overrides conversation default (`10..4,000`) |

**Response (`200 OK`):**
```json
{
  "raw_accounting": {
    "tokenizer": "tiktoken:cl100k_base",
    "context_ceiling": 200,
    "completion_reserve": 50,
    "system_tokens": 22,
    "summary_tokens": 0,
    "history_tokens": 180,
    "input_tokens": 202,
    "total_reserved_usage": 252,
    "free_tokens": -52,
    "fits": false
  },
  "fitted": {
    "messages": [],
    "kept_history": [],
    "evicted_history": [],
    "eviction_log": [],
    "accounting": { "fits": true, "total_reserved_usage": 190 }
  },
  "rolling_summary": "PROJECT: Orion-7",
  "system_prompt": "You are a precise technical assistant..."
}
```
Returns `404` if conversation is missing, or `422` if `ContextWindowError` occurs (e.g., protected system prompt + reserve exceeds ceiling).

---

## 5. Assessment Runs & Traces

### `POST /api/v1/runs`
Queues an assessment task in a background worker.

**Request Body:**
| Field | Type | Required | Constraints / Default |
| --- | --- | --- | --- |
| `task` | `string` | Yes | `"task1" \| "task2" \| "task3" \| "task4" \| "task5" \| "guardrails" \| "all"` |
| `context_ceiling` | `integer` | No | `64..128,000`; default `400` |
| `completion_reserve` | `integer` | No | `0..32,000`; default `80` |
| `summary_max_tokens` | `integer` | No | `10..4,000`; default `100` |
| `total_turns` | `integer` | No | `10..250`; default `200` |

**Response (`202 Accepted`):** `AssessmentRunOut` with `status: "queued"`.

```bash
curl -sS -X POST http://localhost:8000/api/v1/runs \
  -H "Content-Type: application/json" \
  -d '{"task":"task5"}'
```

### `GET /api/v1/runs`
Lists assessment runs ordered by `created_at DESC`.

**Query Params:** `limit` (`1..100`, default `25`), `offset` (`>= 0`, default `0`).

**Response (`200 OK`):** `AssessmentRunOut[]`.

### `GET /api/v1/runs/{run_id}`
Retrieves a single run's status, config, `result_json`, and `error_message` (if failed).

**Response (`200 OK`):** `AssessmentRunOut` | `404 Not Found`.

### `GET /api/v1/runs/{run_id}/traces`
Returns paginated structured trace events recorded during the run.

**Query Params:** `limit` (`1..500`, default `100`), `offset` (`>= 0`, default `0`).

**Response (`200 OK`):**
```json
{
  "run_id": "uuid",
  "task_name": "task5",
  "count": 11,
  "events": []
}
```

### `GET /api/v1/runs/{run_id}/export`
Downloads all trace events for the run as a JSON attachment (`Content-Disposition: attachment; filename="trace-<run_id>.json"`).

**Response (`200 OK`):**
```json
{
  "run_id": "uuid",
  "task_name": "task5",
  "status": "completed",
  "tokenizer": "tiktoken:cl100k_base",
  "config": {},
  "event_count": 11,
  "events": []
}
```
