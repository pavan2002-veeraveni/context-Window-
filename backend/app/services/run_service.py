"""Background execution and persistence service for assessment runs."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.config import settings
from app.core.tasks import (
    run_guardrails_demo,
    run_task1_accounting,
    run_task2_sliding_window,
    run_task3_rolling_summary,
    run_task4_overflow,
    run_task5_quality_delta,
)
from app.core.tokens import get_tokenizer
from app.db import SessionLocal
from app.models import AssessmentRun, EvictionEvent, TraceRecord


def execute_assessment_run(run_id: str, task: str, config: dict[str, Any]) -> None:
    """Execute an assessment task in a background worker and persist results + traces."""
    db = SessionLocal()
    try:
        run = db.get(AssessmentRun, run_id)
        if not run:
            return
        run.status = "running"
        db.commit()

        tok = get_tokenizer(settings.tokenizer_kind)
        ceiling = int(config.get("context_ceiling", settings.default_context_ceiling))
        reserve = int(config.get("completion_reserve", settings.default_completion_reserve))
        summary_max = int(config.get("summary_max_tokens", settings.default_summary_max_tokens))
        total_turns = int(config.get("total_turns", 200))

        if task == "task1":
            result = run_task1_accounting(context_ceiling=ceiling, completion_reserve=reserve, tokenizer=tok)
        elif task == "task2":
            result = run_task2_sliding_window(context_ceiling=ceiling, completion_reserve=reserve, tokenizer=tok)
        elif task == "task3":
            result = run_task3_rolling_summary(
                context_ceiling=ceiling, completion_reserve=reserve, summary_max_tokens=summary_max, tokenizer=tok
            )
        elif task == "task4":
            result = run_task4_overflow(
                total_turns=total_turns,
                context_ceiling=ceiling,
                completion_reserve=reserve,
                summary_max_tokens=summary_max,
                max_steps=settings.default_max_steps,
                tokenizer=tok,
            )
        elif task == "task5":
            result = run_task5_quality_delta(
                context_ceiling=ceiling,
                completion_reserve=reserve,
                summary_max_tokens=summary_max,
                tokenizer=tok,
            )
        elif task == "guardrails":
            result = run_guardrails_demo(tokenizer=tok)
        elif task == "all":
            result = {
                "task1": run_task1_accounting(context_ceiling=ceiling, completion_reserve=reserve, tokenizer=tok),
                "task2": run_task2_sliding_window(context_ceiling=ceiling, completion_reserve=reserve, tokenizer=tok),
                "task3": run_task3_rolling_summary(
                    context_ceiling=ceiling, completion_reserve=reserve, summary_max_tokens=summary_max, tokenizer=tok
                ),
                "task4": run_task4_overflow(
                    total_turns=total_turns,
                    context_ceiling=ceiling,
                    completion_reserve=reserve,
                    summary_max_tokens=summary_max,
                    max_steps=settings.default_max_steps,
                    tokenizer=tok,
                ),
                "task5": run_task5_quality_delta(
                    context_ceiling=ceiling,
                    completion_reserve=reserve,
                    summary_max_tokens=summary_max,
                    tokenizer=tok,
                ),
                "guardrails": run_guardrails_demo(tokenizer=tok),
            }
        else:
            raise ValueError(f"Unknown task: {task}")

        # Persist eviction events from single-task or combined ("all") runs
        evictions: list[dict[str, Any]] = []
        if isinstance(result, dict):
            if isinstance(result.get("eviction_log"), list):
                evictions.extend(result["eviction_log"])
            else:
                for v in result.values():
                    if isinstance(v, dict) and isinstance(v.get("eviction_log"), list):
                        evictions.extend(v["eviction_log"])

        for ev in evictions:
            db.add(
                EvictionEvent(
                    run_id=run.id,
                    turn_index=int(ev.get("turn_index", 0)),
                    roles_json=ev.get("roles", []),
                    tokens_freed=int(ev.get("tokens_freed", 0)),
                    reason=str(ev.get("reason", "")),
                )
            )

        # Persist trace records
        trace_blocks = []
        if isinstance(result, dict) and "trace" in result:
            trace_blocks.append(result["trace"])
        elif isinstance(result, dict):
            for v in result.values():
                if isinstance(v, dict) and "trace" in v:
                    trace_blocks.append(v["trace"])

        for tb in trace_blocks:
            for ev in tb.get("events", []):
                db.add(
                    TraceRecord(
                        run_id=run.id,
                        operation=str(ev.get("operation", "unknown")),
                        attempt=int(ev.get("attempt", 1)),
                        outcome=str(ev.get("outcome", "unknown")),
                        failure_category=ev.get("failure_category"),
                        duration_ms=int(float(ev.get("duration_ms", 0))),
                        payload_json=ev,
                    )
                )

        run.result_json = result
        run.status = "completed"
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        db.rollback()
        run = db.get(AssessmentRun, run_id)
        if run:
            run.status = "failed"
            run.error_message = str(exc)
            run.completed_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()
