"""Reusable guardrails: step cap, per-call timeout, capped exponential retry, validation/quarantine."""
from __future__ import annotations

import concurrent.futures
import time
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

from app.core.errors import (
    OutputValidationError,
    ProviderTimeoutError,
    StepLimitExceededError,
    TransientProviderError,
)
from app.core.tracer import TraceRecorder

T = TypeVar("T")


@dataclass(frozen=True)
class GuardrailConfig:
    max_steps: int = 250
    timeout_s: float = 5.0
    max_retries: int = 3
    base_backoff_s: float = 0.05
    max_payload_chars: int = 100_000


class StepLimiter:
    """Enforces a hard configurable cap on loop iterations or API hops."""

    def __init__(self, max_steps: int, tracer: TraceRecorder | None = None) -> None:
        if max_steps < 1:
            raise ValueError("max_steps must be >= 1")
        self.max_steps = max_steps
        self.steps = 0
        self.tracer = tracer

    def tick(self, operation: str = "workflow_step") -> int:
        self.steps += 1
        if self.steps > self.max_steps:
            if self.tracer:
                self.tracer.record(
                    operation=operation,
                    outcome="stopped_step_limit",
                    failure_category=StepLimitExceededError.category,
                    metadata={"steps": self.steps - 1, "max_steps": self.max_steps},
                )
            raise StepLimitExceededError(
                f"Hard step limit reached ({self.max_steps} steps) during {operation}"
            )
        return self.steps


def call_with_timeout_and_retry(
    fn: Callable[[], T],
    *,
    operation: str,
    timeout_s: float = 5.0,
    max_retries: int = 3,
    base_backoff_s: float = 0.05,
    sleep_fn: Callable[[float], None] = time.sleep,
    tracer: TraceRecorder | None = None,
    token_accounting: dict[str, Any] | None = None,
) -> T:
    """Execute a callable with finite per-call timeout and capped exponential retry.

    Only retries TransientProviderError. Validation and budget errors fail immediately.
    """
    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        start = time.perf_counter()
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        try:
            future = pool.submit(fn)
            result = future.result(timeout=timeout_s)
            duration_ms = (time.perf_counter() - start) * 1000.0
            if tracer:
                tracer.record(
                    operation=operation,
                    outcome="success",
                    attempt=attempt,
                    timeout_s=timeout_s,
                    duration_ms=duration_ms,
                    token_accounting=token_accounting,
                )
            return result
        except concurrent.futures.TimeoutError as exc:
            duration_ms = (time.perf_counter() - start) * 1000.0
            if tracer:
                tracer.record(
                    operation=operation,
                    outcome="timeout",
                    attempt=attempt,
                    timeout_s=timeout_s,
                    duration_ms=duration_ms,
                    token_accounting=token_accounting,
                    failure_category=ProviderTimeoutError.category,
                    metadata={"detail": f"Call exceeded timeout of {timeout_s}s"},
                )
            raise ProviderTimeoutError(
                f"Operation '{operation}' timed out after {timeout_s}s"
            ) from exc
        except TransientProviderError as exc:
            duration_ms = (time.perf_counter() - start) * 1000.0
            last_error = exc
            will_retry = attempt < max_retries
            backoff = base_backoff_s * (2 ** (attempt - 1))
            if tracer:
                tracer.record(
                    operation=operation,
                    outcome="retrying" if will_retry else "failed_retries_exhausted",
                    attempt=attempt,
                    timeout_s=timeout_s,
                    duration_ms=duration_ms,
                    token_accounting=token_accounting,
                    failure_category=TransientProviderError.category,
                    metadata={"error": str(exc), "backoff_s": backoff if will_retry else 0.0},
                )
            if will_retry:
                sleep_fn(backoff)
            else:
                raise
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    assert last_error is not None
    raise last_error


def validate_model_output(
    output: Any,
    *,
    operation: str = "model_output_validation",
    max_chars: int = 20_000,
    tracer: TraceRecorder | None = None,
) -> str:
    """Validate model or summarizer output before returning or persisting it.

    Invalid output is quarantined with a clear reason and never returned as trusted.
    """
    reason: str | None = None
    if not isinstance(output, str):
        reason = f"Expected string output, got {type(output).__name__}"
    elif not output.strip():
        reason = "Empty or whitespace-only output"
    elif len(output) > max_chars:
        reason = f"Output length {len(output)} exceeds max {max_chars} chars"
    elif "\x00" in output or "[CORRUPT_OUTPUT]" in output:
        reason = "Output contains forbidden control characters or corruption marker"

    if reason:
        if tracer:
            tracer.record(
                operation=operation,
                outcome="quarantined",
                failure_category=OutputValidationError.category,
                metadata={
                    "reason": reason,
                    "quarantined_preview": str(output)[:120],
                },
            )
        raise OutputValidationError(f"Output quarantined: {reason}")

    return output.strip()
