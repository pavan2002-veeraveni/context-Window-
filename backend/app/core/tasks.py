"""All five Topic 2 assessment tasks plus guardrail demonstration runner."""
from __future__ import annotations

import time
import uuid
from typing import Any

from app.core.context import compute_accounting, fit_sliding_window
from app.core.errors import (
    ContextBudgetExceededError,
    OutputValidationError,
    ProviderTimeoutError,
    StepLimitExceededError,
    TransientProviderError,
)
from app.core.guardrails import StepLimiter, call_with_timeout_and_retry, validate_model_output
from app.core.simulator import LOCAL_MODEL_ID, call_model
from app.core.summarizer import fit_with_rolling_summary
from app.core.tokens import Tokenizer, get_tokenizer
from app.core.tracer import TraceRecorder

DEFAULT_SYSTEM_PROMPT = (
    "You are a precise technical assistant. Stay accurate, concise, and faithful to the "
    "conversation history and any rolling summary notes."
)

# Five predefined recall questions and ground-truth rubric for Task 5
RECALL_FACTS: list[tuple[str, str, str]] = [
    ("PROJECT", "Orion-7", "What is the PROJECT name?"),
    ("DEADLINE", "2026-11-30", "What is the DEADLINE?"),
    ("BUDGET", "$42,500", "What is the BUDGET?"),
    ("OWNER", "Maya Chen", "Who is the OWNER?"),
    ("REGION", "eu-central-1", "What is the deployment REGION?"),
]


def run_task1_accounting(
    *,
    system: str = DEFAULT_SYSTEM_PROMPT,
    summary: str = "",
    history: list[dict[str, str]] | None = None,
    context_ceiling: int = 512,
    completion_reserve: int = 100,
    tokenizer: Tokenizer | None = None,
) -> dict[str, Any]:
    """Task 1: Window accounting before a model call."""
    tok = tokenizer or get_tokenizer("deterministic")
    run_id = f"task1-{uuid.uuid4().hex[:8]}"
    tracer = TraceRecorder(run_id, "task1_window_accounting", tok.name)

    hist = history if history is not None else [
        {"role": "user", "content": "PROJECT: Orion-7. Please track our release plan."},
        {"role": "assistant", "content": "Noted. Tracking PROJECT: Orion-7 release plan."},
    ]
    start = time.perf_counter()
    acc = compute_accounting(
        system,
        hist,
        summary=summary,
        context_ceiling=context_ceiling,
        completion_reserve=completion_reserve,
        tokenizer=tok,
    )
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    tracer.record(
        operation="window_accounting",
        outcome="fits" if acc.fits else "overflow_detected",
        duration_ms=elapsed_ms,
        token_accounting=acc.to_dict(),
    )
    return {
        "run_id": run_id,
        "task": "task1_window_accounting",
        "accounting": acc.to_dict(),
        "trace": tracer.to_dict(),
    }


def run_task2_sliding_window(
    *,
    system: str = DEFAULT_SYSTEM_PROMPT,
    context_ceiling: int = 220,
    completion_reserve: int = 60,
    turn_count: int = 12,
    tokenizer: Tokenizer | None = None,
) -> dict[str, Any]:
    """Task 2: Oldest-first sliding-window eviction preserving system prompt."""
    tok = tokenizer or get_tokenizer("deterministic")
    run_id = f"task2-{uuid.uuid4().hex[:8]}"
    tracer = TraceRecorder(run_id, "task2_sliding_window", tok.name)

    history: list[dict[str, str]] = []
    for i in range(1, turn_count + 1):
        history.append({"role": "user", "content": f"Turn {i}: Discussing module {i} latency and scaling."})
        history.append({"role": "assistant", "content": f"Ack turn {i}: Recorded module {i} scaling notes."})

    start = time.perf_counter()
    fit = fit_sliding_window(
        system,
        history,
        context_ceiling=context_ceiling,
        completion_reserve=completion_reserve,
        tokenizer=tok,
    )
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    tracer.record(
        operation="sliding_window_fit",
        outcome="success",
        duration_ms=elapsed_ms,
        token_accounting=fit.accounting.to_dict(),
        metadata={
            "kept_messages": len(fit.kept_history),
            "evicted_messages": len(fit.evicted_history),
            "system_preserved": fit.messages[0]["content"] == system,
        },
    )
    return {
        "run_id": run_id,
        "task": "task2_sliding_window",
        "system_preserved": fit.messages[0]["content"] == system,
        "kept_count": len(fit.kept_history),
        "evicted_count": len(fit.evicted_history),
        "eviction_log": [e.to_dict() for e in fit.eviction_log],
        "accounting": fit.accounting.to_dict(),
        "trace": tracer.to_dict(),
    }


def run_task3_rolling_summary(
    *,
    system: str = DEFAULT_SYSTEM_PROMPT,
    context_ceiling: int = 260,
    completion_reserve: int = 60,
    summary_max_tokens: int = 80,
    tokenizer: Tokenizer | None = None,
) -> dict[str, Any]:
    """Task 3: Fold evicted turns into a compact rolling memo re-injected as a system note."""
    tok = tokenizer or get_tokenizer("deterministic")
    run_id = f"task3-{uuid.uuid4().hex[:8]}"
    tracer = TraceRecorder(run_id, "task3_rolling_summary", tok.name)

    history: list[dict[str, str]] = [
        {"role": "user", "content": "PROJECT: Orion-7. DEADLINE: 2026-11-30."},
        {"role": "assistant", "content": "Recorded PROJECT: Orion-7 and DEADLINE: 2026-11-30."},
        {"role": "user", "content": "BUDGET: $42,500. OWNER: Maya Chen."},
        {"role": "assistant", "content": "Recorded BUDGET: $42,500 and OWNER: Maya Chen."},
    ]
    for i in range(1, 11):
        history.append({"role": "user", "content": f"Status update {i}: verifying integration tests for service {i}."})
        history.append({"role": "assistant", "content": f"Status update {i} acknowledged and logged."})

    res = fit_with_rolling_summary(
        system,
        history,
        existing_summary="",
        context_ceiling=context_ceiling,
        completion_reserve=completion_reserve,
        summary_max_tokens=summary_max_tokens,
        tokenizer=tok,
        tracer=tracer,
    )
    tracer.record(
        operation="rolling_summary_fit",
        outcome="success",
        token_accounting=res.fit_result.accounting.to_dict(),
        metadata={
            "evicted_count": res.evicted_count,
            "summary_tokens": res.summary_tokens,
            "summary_reinjected": any("Conversation so far:" in m["content"] for m in res.fit_result.messages),
        },
    )
    return {
        "run_id": run_id,
        "task": "task3_rolling_summary",
        "updated_summary": res.updated_summary,
        "summary_tokens": res.summary_tokens,
        "evicted_count": res.evicted_count,
        "kept_count": len(res.fit_result.kept_history),
        "accounting": res.fit_result.accounting.to_dict(),
        "trace": tracer.to_dict(),
    }


def run_task4_overflow(
    *,
    system: str = DEFAULT_SYSTEM_PROMPT,
    total_turns: int = 200,
    context_ceiling: int = 400,
    completion_reserve: int = 80,
    summary_max_tokens: int = 90,
    max_steps: int = 250,
    tokenizer: Tokenizer | None = None,
) -> dict[str, Any]:
    """Task 4: Feed 200 turns through the real window manager and prove zero overflow errors."""
    tok = tokenizer or get_tokenizer("deterministic")
    run_id = f"task4-{uuid.uuid4().hex[:8]}"
    tracer = TraceRecorder(run_id, "task4_overflow_200_turns", tok.name)
    limiter = StepLimiter(max_steps=max_steps, tracer=tracer)

    start_all = time.perf_counter()
    history: list[dict[str, str]] = []
    rolling_summary = ""
    total_evictions = 0
    max_observed_usage = 0
    overflow_errors = 0
    calls_completed = 0

    for turn_idx in range(1, total_turns + 1):
        limiter.tick(operation="overflow_turn")
        user_msg = {
            "role": "user",
            "content": (
                f"Turn {turn_idx}: Telemetry batch {turn_idx} processed. "
                + (f"PROJECT: Orion-7. " if turn_idx == 1 else "")
                + f"Latency={12 + (turn_idx % 7)}ms, status=ok."
            ),
        }
        history.append(user_msg)

        res = fit_with_rolling_summary(
            system,
            history,
            existing_summary=rolling_summary,
            context_ceiling=context_ceiling,
            completion_reserve=completion_reserve,
            summary_max_tokens=summary_max_tokens,
            tokenizer=tok,
            tracer=tracer,
        )
        rolling_summary = res.updated_summary
        history = list(res.fit_result.kept_history)
        total_evictions += res.evicted_count

        acc = res.fit_result.accounting
        max_observed_usage = max(max_observed_usage, acc.total_reserved_usage)
        if not acc.fits or acc.total_reserved_usage > context_ceiling:
            overflow_errors += 1

        reply, _ = call_model(
            res.fit_result.messages,
            mode="local",
            tracer=tracer,
            token_accounting=acc.to_dict(),
        )
        history.append({"role": "assistant", "content": reply})
        calls_completed += 1

    elapsed_ms = round((time.perf_counter() - start_all) * 1000.0, 2)
    return {
        "run_id": run_id,
        "task": "task4_overflow_200_turns",
        "total_turns": total_turns,
        "calls_completed": calls_completed,
        "total_evictions": total_evictions,
        "max_observed_usage": max_observed_usage,
        "context_ceiling": context_ceiling,
        "completion_reserve": completion_reserve,
        "overflow_errors": overflow_errors,
        "stayed_within_ceiling": overflow_errors == 0 and max_observed_usage <= context_ceiling,
        "elapsed_ms": elapsed_ms,
        "final_summary": rolling_summary,
        "trace": tracer.to_dict(),
    }


def _score_answer(expected_value: str, answer: str) -> float:
    """Explicit deterministic rubric: 1.0 for exact value recall, 0.0 otherwise."""
    return 1.0 if expected_value.lower() in answer.lower() else 0.0


def run_task5_quality_delta(
    *,
    system: str = DEFAULT_SYSTEM_PROMPT,
    context_ceiling: int = 260,
    completion_reserve: int = 60,
    summary_max_tokens: int = 100,
    filler_turns: int = 18,
    tokenizer: Tokenizer | None = None,
) -> dict[str, Any]:
    """Task 5: Compare truncation vs rolling summary on 5 predefined recall questions."""
    tok = tokenizer or get_tokenizer("deterministic")
    run_id = f"task5-{uuid.uuid4().hex[:8]}"
    tracer = TraceRecorder(run_id, "task5_quality_delta", tok.name)

    # Seed early conversation with the 5 target facts
    base_history: list[dict[str, str]] = []
    for key, val, _ in RECALL_FACTS:
        base_history.append({"role": "user", "content": f"Remember this critical fact: {key}: {val}."})
        base_history.append({"role": "assistant", "content": f"Confirmed, I have noted {key}: {val}."})

    # Add enough filler turns to force eviction of the early facts under the configured ceiling
    for i in range(1, filler_turns + 1):
        base_history.append({"role": "user", "content": f"Filler update {i}: routine health check passed on node-{i}."})
        base_history.append({"role": "assistant", "content": f"Acknowledged filler update {i} for node-{i}."})

    # Strategy A: Truncation only (sliding window without summary)
    trunc_fit = fit_sliding_window(
        system,
        base_history,
        summary="",
        context_ceiling=context_ceiling,
        completion_reserve=completion_reserve,
        tokenizer=tok,
    )

    # Strategy B: Rolling summary
    sum_res = fit_with_rolling_summary(
        system,
        base_history,
        existing_summary="",
        context_ceiling=context_ceiling,
        completion_reserve=completion_reserve,
        summary_max_tokens=summary_max_tokens,
        tokenizer=tok,
        tracer=tracer,
    )

    per_question: list[dict[str, Any]] = []
    trunc_total = 0.0
    sum_total = 0.0

    for key, expected_val, question in RECALL_FACTS:
        q_msg = {"role": "user", "content": question}

        # Evaluate Truncation
        t_fit_q = fit_sliding_window(
            system,
            trunc_fit.kept_history + [q_msg],
            summary="",
            context_ceiling=context_ceiling,
            completion_reserve=completion_reserve,
            tokenizer=tok,
        )
        t_ans, _ = call_model(t_fit_q.messages, mode="local", tracer=tracer, token_accounting=t_fit_q.accounting.to_dict())
        t_score = _score_answer(expected_val, t_ans)
        trunc_total += t_score

        # Evaluate Rolling Summary
        s_fit_q = fit_sliding_window(
            system,
            sum_res.fit_result.kept_history + [q_msg],
            summary=sum_res.updated_summary,
            context_ceiling=context_ceiling,
            completion_reserve=completion_reserve,
            tokenizer=tok,
        )
        s_ans, _ = call_model(s_fit_q.messages, mode="local", tracer=tracer, token_accounting=s_fit_q.accounting.to_dict())
        s_score = _score_answer(expected_val, s_ans)
        sum_total += s_score

        per_question.append({
            "fact_key": key,
            "question": question,
            "expected": expected_val,
            "truncation_answer": t_ans,
            "truncation_score": t_score,
            "summary_answer": s_ans,
            "summary_score": s_score,
            "delta": round(s_score - t_score, 3),
        })

    n = len(RECALL_FACTS)
    trunc_avg = round(trunc_total / n, 3)
    sum_avg = round(sum_total / n, 3)

    return {
        "run_id": run_id,
        "task": "task5_quality_delta",
        "benchmark_label": f"Simulated local benchmark ({LOCAL_MODEL_ID}) — not external LLM or human evaluation",
        "rubric": "1.0 if exact ground-truth value appears in model answer, else 0.0",
        "config": {
            "context_ceiling": context_ceiling,
            "completion_reserve": completion_reserve,
            "summary_max_tokens": summary_max_tokens,
            "filler_turns": filler_turns,
            "tokenizer": tok.name,
        },
        "rolling_summary_used": sum_res.updated_summary,
        "per_question": per_question,
        "truncation_aggregate": trunc_avg,
        "summary_aggregate": sum_avg,
        "aggregate_delta": round(sum_avg - trunc_avg, 3),
        "trace": tracer.to_dict(),
    }


def run_guardrails_demo(tokenizer: Tokenizer | None = None) -> dict[str, Any]:
    """Exercise all required guardrails and record structured error-path trace."""
    tok = tokenizer or get_tokenizer("deterministic")
    run_id = f"guardrails-{uuid.uuid4().hex[:8]}"
    tracer = TraceRecorder(run_id, "guardrails_error_paths", tok.name)
    results: dict[str, str] = {}

    # 1. Step limit
    limiter = StepLimiter(max_steps=2, tracer=tracer)
    try:
        for _ in range(3):
            limiter.tick(operation="demo_loop")
    except StepLimitExceededError as exc:
        results["step_limit"] = str(exc)

    # 2. Timeout firing
    try:
        call_with_timeout_and_retry(
            lambda: time.sleep(0.25),
            operation="slow_provider_call",
            timeout_s=0.05,
            max_retries=1,
            tracer=tracer,
        )
    except ProviderTimeoutError as exc:
        results["timeout"] = str(exc)

    # 3. Transient retry with exponential backoff (succeeds on 3rd attempt)
    attempts = {"n": 0}
    def _flaky() -> str:
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise TransientProviderError(f"Simulated 503 on attempt {attempts['n']}")
        return "Recovered on attempt 3"

    recovered = call_with_timeout_and_retry(
        _flaky,
        operation="flaky_provider_call",
        timeout_s=1.0,
        max_retries=3,
        base_backoff_s=0.01,
        sleep_fn=lambda _: None,
        tracer=tracer,
    )
    results["retry"] = recovered

    # 4. Budget rejection
    try:
        fit_sliding_window(
            "System prompt " * 50,
            [],
            context_ceiling=50,
            completion_reserve=20,
            tokenizer=tok,
        )
    except ContextBudgetExceededError as exc:
        tracer.record(
            operation="budget_check",
            outcome="rejected",
            failure_category=ContextBudgetExceededError.category,
            metadata={"reason": str(exc)},
        )
        results["budget_rejection"] = str(exc)

    # 5. Output validation & quarantine
    try:
        validate_model_output("Bad payload [CORRUPT_OUTPUT]", operation="output_check", tracer=tracer)
    except OutputValidationError as exc:
        results["output_quarantine"] = str(exc)

    return {
        "run_id": run_id,
        "task": "guardrails_error_paths",
        "results": results,
        "trace": tracer.to_dict(),
    }
