"""Task 3: Deterministic local rolling summarizer with bounded token budget and validation."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Sequence

from app.core.context import FitResult, fit_sliding_window
from app.core.errors import InvalidBudgetError
from app.core.guardrails import call_with_timeout_and_retry, validate_model_output
from app.core.tokens import Tokenizer, get_tokenizer
from app.core.tracer import TraceRecorder

_FACT_RE = re.compile(
    r"(?:FACT|DECISION|BUDGET|DEADLINE|OWNER|REGION|PROJECT|CODE|TARGET|SLA|ALERT)\s*[:=-]\s*[^.\n;]+",
    re.IGNORECASE,
)


@dataclass
class RollingSummaryResult:
    fit_result: FitResult
    previous_summary: str
    updated_summary: str
    summary_tokens: int
    evicted_count: int


def deterministic_summarize(
    existing_summary: str,
    evicted_messages: Sequence[dict[str, str]],
    *,
    summary_max_tokens: int = 180,
    tokenizer: Tokenizer | None = None,
) -> str:
    """Fold evicted turns into a compact, bounded, deterministic memo.

    Prioritizes structured facts (e.g. 'PROJECT: Apollo', 'DEADLINE: 2026-11-15')
    and concise turn digests, deduplicating and capping strictly to summary_max_tokens.
    """
    if summary_max_tokens < 10:
        raise InvalidBudgetError(f"summary_max_tokens must be >= 10, got {summary_max_tokens}")
    tok = tokenizer or get_tokenizer("deterministic")

    items: list[str] = []
    seen: set[str] = set()

    def _add(entry: str) -> None:
        cleaned = " ".join(entry.strip().split())
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            items.append(cleaned)

    # Preserve existing memo items first
    if existing_summary.strip():
        for part in existing_summary.split(" | "):
            _add(part)

    # Extract high-signal facts from evicted messages
    for msg in evicted_messages:
        content = msg.get("content", "")
        facts = _FACT_RE.findall(content)
        if facts:
            for fact in facts:
                _add(fact)
        else:
            # Fallback: compact first-clause digest
            role = msg.get("role", "msg")
            snippet = " ".join(content.strip().split())[:80]
            if snippet:
                _add(f"{role}: {snippet}")

    # Enforce strict token budget (keep newest/most salient items within budget, prioritizing facts)
    fact_items = [it for it in items if _FACT_RE.match(it)]
    other_items = [it for it in items if not _FACT_RE.match(it)]

    selected: list[str] = []
    # First fit structured facts, then fill remaining space with recent non-fact digests
    for candidate in fact_items + other_items[-6:]:
        trial = " | ".join(selected + [candidate])
        if tok.count_text(trial) <= summary_max_tokens:
            selected.append(candidate)

    if not selected and items:
        # Hard word-level truncation to guarantee budget compliance
        words = items[-1].split()
        while words and tok.count_text(" ".join(words)) > summary_max_tokens:
            words.pop()
        return " ".join(words) or "Summary compacted."

    return " | ".join(selected)


def fit_with_rolling_summary(
    system: str,
    history: Sequence[dict[str, str]],
    *,
    existing_summary: str = "",
    context_ceiling: int = 8000,
    completion_reserve: int = 800,
    summary_max_tokens: int = 180,
    tokenizer: Tokenizer | None = None,
    summarizer_fn: Callable[[str, Sequence[dict[str, str]]], str] | None = None,
    timeout_s: float = 5.0,
    max_retries: int = 3,
    tracer: TraceRecorder | None = None,
) -> RollingSummaryResult:
    """Fit context; if turns are evicted, fold them into a bounded rolling summary and re-fit."""
    tok = tokenizer or get_tokenizer("deterministic")

    initial_fit = fit_sliding_window(
        system,
        history,
        summary=existing_summary,
        context_ceiling=context_ceiling,
        completion_reserve=completion_reserve,
        tokenizer=tok,
    )

    if not initial_fit.evicted_history:
        return RollingSummaryResult(
            fit_result=initial_fit,
            previous_summary=existing_summary,
            updated_summary=existing_summary,
            summary_tokens=initial_fit.accounting.summary_tokens,
            evicted_count=0,
        )

    def _run_summarizer() -> str:
        if summarizer_fn is not None:
            return summarizer_fn(existing_summary, initial_fit.evicted_history)
        return deterministic_summarize(
            existing_summary,
            initial_fit.evicted_history,
            summary_max_tokens=summary_max_tokens,
            tokenizer=tok,
        )

    raw_summary = call_with_timeout_and_retry(
        _run_summarizer,
        operation="rolling_summarizer",
        timeout_s=timeout_s,
        max_retries=max_retries,
        tracer=tracer,
        token_accounting=initial_fit.accounting.to_dict(),
    )

    validated_summary = validate_model_output(
        raw_summary,
        operation="rolling_summary_validation",
        max_chars=summary_max_tokens * 12,
        tracer=tracer,
    )

    # Enforce hard token cap even if custom/LLM summarizer returned more tokens
    if tok.count_text(validated_summary) > summary_max_tokens:
        words = validated_summary.split()
        while words and tok.count_text(" ".join(words)) > summary_max_tokens:
            words.pop()
        validated_summary = " ".join(words) or "Summary compacted."

    # Re-fit with the newly updated rolling summary injected as a separate system note
    refit = fit_sliding_window(
        system,
        initial_fit.kept_history,
        summary=validated_summary,
        context_ceiling=context_ceiling,
        completion_reserve=completion_reserve,
        tokenizer=tok,
    )

    return RollingSummaryResult(
        fit_result=refit,
        previous_summary=existing_summary,
        updated_summary=validated_summary,
        summary_tokens=refit.accounting.summary_tokens,
        evicted_count=len(initial_fit.evicted_history) + len(refit.evicted_history),
    )
