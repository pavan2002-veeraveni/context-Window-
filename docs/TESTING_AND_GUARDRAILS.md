# Testing & Guardrails — Context Window Manager (Topic 2)

## 1. Running Automated Tests

```bash
# Run full suite (domain + REST API integration tests)
PYTHONPATH=backend pytest backend/tests -v --tb=short

# Using Make
make test
```

On Windows PowerShell:
```powershell
$env:PYTHONPATH="backend"
pytest backend/tests -v --tb=short
```

---

## 2. Test Matrix (20 Automated Tests)

### 2.1 Domain & Task Tests ([backend/tests/test_domain.py](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/backend/tests/test_domain.py))

All domain tests use `DeterministicFakeTokenizer` for fast, offline, reproducible verification of both success and failure paths.

| Test Class | Test Method | Verified Behavior |
| --- | --- | --- |
| `TestTask1WindowAccounting` | `test_accounting_success_fits` | `total_reserved_usage = input_tokens + reserve`, `free_tokens = ceiling - total_reserved_usage >= 0`, `fits=True`. |
| `TestTask1WindowAccounting` | `test_accounting_failure_invalid_limits` | Rejects `reserve >= ceiling` and `ceiling <= 0` with `InvalidBudgetError`. |
| `TestTask2SlidingWindow` | `test_sliding_window_evicts_oldest_and_preserves_system` | Oldest turns evicted, primary system prompt preserved, fitted request stays `<= 180`. |
| `TestTask2SlidingWindow` | `test_sliding_window_failure_impossible_budget` | Oversized protected system prompt raises `ContextBudgetExceededError`. |
| `TestTask3RollingSummary` | `test_rolling_summary_reinjected_and_bounded` | Evicted turns fold into non-empty summary `<= 60` tokens and final window fits. |
| `TestTask3RollingSummary` | `test_rolling_summary_failure_quarantines_corrupt_output` | `[CORRUPT_OUTPUT]` marker triggers `OutputValidationError`. |
| `TestTask3RollingSummary` | `test_rolling_summary_failure_invalid_budget` | `summary_max_tokens < 10` raises `InvalidBudgetError`. |
| `TestTask4Overflow200Turns` | `test_200_turns_zero_overflow_errors` | Completes 200 turns with `0` overflow errors and `max_observed_usage <= 350`. |
| `TestTask4Overflow200Turns` | `test_overflow_failure_step_limit_enforced` | `max_steps=5` stops 20-turn run with `StepLimitExceededError`. |
| `TestTask5QualityDelta` | `test_quality_delta_summary_outperforms_truncation` | Rolling summary beats truncation across 5 recall questions (`aggregate_delta > 0.0`). |
| `TestTask5QualityDelta` | `test_quality_delta_failure_invalid_ceiling` | `context_ceiling <= completion_reserve` raises `InvalidBudgetError`. |
| `TestGuardrailsAndTracing` | `test_timeout_fires_and_is_traced` | Slow callable triggers `ProviderTimeoutError` and traces `outcome="timeout"`. |
| `TestGuardrailsAndTracing` | `test_retry_exponential_backoff_capped` | Backoff follows `[0.1, 0.2]`, stops after `max_retries=3`, traces `failed_retries_exhausted`. |
| `TestGuardrailsAndTracing` | `test_output_quarantine_and_secret_redaction` | Whitespace output quarantined; `authorization` & `api_key` values redacted. |
| `TestGuardrailsAndTracing` | `test_guardrails_demo_runner` | Verifies all 5 guardrail outcomes are captured in `run_guardrails_demo()`. |

### 2.2 REST API Integration Tests ([backend/tests/test_api.py](file:///c:/Users/chinn/Downloads/context-window-app/context-window-app/backend/tests/test_api.py))

Uses FastAPI `TestClient` against a temporary SQLite database (`cw_test_api.db`) with `TOKENIZER_KIND=deterministic`.

| Test Method | Verified Flow |
| --- | --- |
| `test_health_and_ready` | `GET /api/v1/health` (`ok`) and `GET /api/v1/ready` (`ready`). |
| `test_conversation_lifecycle_and_window_fit` | Creates conversation → appends 12 turns → calls `POST /api/v1/window/fit` with rolling summary → verifies `fits=True` and usage `<= 200`. |
| `test_start_run_and_export_trace` | Starts `task5` (`202`) → checks completion → exports JSON trace containing `events`. |
| `test_invalid_budget_returns_400_and_limits_update` | Verifies `/window/fit` and `PATCH /limits` return `400` on invalid budget, valid `PATCH` updates ceiling, and unknown conversation returns `404`. |
| `test_run_all_persists_evictions_and_validates_turn_cap` | Rejects `total_turns=300` (`422`), runs `task="all"` (`202`), and confirms `EvictionEvent` rows are persisted. |

---

## 3. Assessment Suite CLI (`backend/scripts/run_task.py`)

```bash
# Run everything and save JSON traces
PYTHONPATH=backend python -m scripts.run_task --task all --save-traces traces

# Run individual tasks
PYTHONPATH=backend python -m scripts.run_task --task 1
PYTHONPATH=backend python -m scripts.run_task --task 2
PYTHONPATH=backend python -m scripts.run_task --task 3
PYTHONPATH=backend python -m scripts.run_task --task 4 --save-traces traces
PYTHONPATH=backend python -m scripts.run_task --task 5 --save-traces traces
PYTHONPATH=backend python -m scripts.run_task --task guardrails --save-traces traces

# Force deterministic tokenizer
PYTHONPATH=backend python -m scripts.run_task --task all --tokenizer deterministic
```

### Task 5 Recall Rubric

Task 5 evaluates 5 fixed early-conversation facts pushed out of window by 18 filler turns:

| Fact Key | Ground Truth Value | Question |
| --- | --- | --- |
| `PROJECT` | `Orion-7` | What is the PROJECT name? |
| `DEADLINE` | `2026-11-30` | What is the DEADLINE? |
| `BUDGET` | `$42,500` | What is the BUDGET? |
| `OWNER` | `Maya Chen` | Who is the OWNER? |
| `REGION` | `eu-central-1` | What is the deployment REGION? |

- **Scoring:** `1.0` if expected value appears case-insensitively in the simulator's answer; `0.0` otherwise.
- **Aggregate:** Mean across all 5 questions for truncation vs. rolling summary, plus `aggregate_delta = summary_aggregate - truncation_aggregate`.
- **Labeling:** Always tagged as `Simulated local benchmark (local-deterministic-simulator-v1) — not external LLM or human evaluation`.

---

## 4. Saved Trace Artifacts (`traces/`)

| File | Generated By | Contents |
| --- | --- | --- |
| `traces/task4_overflow_200_turns.json` | `--task 4 --save-traces traces` | 200-turn overflow run proving 0 overflow errors and bounded summaries. |
| `traces/task5_quality_delta.json` | `--task 5 --save-traces traces` | Per-call trace events across truncation and summary recall evaluations. |
| `traces/guardrails_error_paths.json` | `--task guardrails --save-traces traces` | Step limit stop, timeout, transient retry recovery, budget rejection, and output quarantine events. |

---

## 5. Frontend Build Verification

In `frontend/`:
```bash
npx tsc --noEmit
npm run build
```

Note: `frontend/src/vite-env.d.ts` provides `/// <reference types="vite/client" />` so TypeScript resolves `import.meta.env` cleanly.

---

## 6. Secret Hygiene Scan

```bash
python backend/scripts/secret_scan.py .
```

Scans source files (skipping `.git`, `node_modules`, `.venv`, `__pycache__`, `dist`, `build`, images, `.pyc`, `.db`) for OpenAI keys (`sk-...`), Google API keys (`AIza...`), AWS Access Keys (`AKIA...`), and PEM private key blocks. Exits non-zero if any match is found.
