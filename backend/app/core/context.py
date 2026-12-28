"""Task 1 (Window accounting) & Task 2 (Oldest-first sliding window eviction)."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Sequence

from app.core.errors import ContextBudgetExceededError, InvalidBudgetError
from app.core.tokens import Tokenizer, get_tokenizer

SUMMARY_PREFIX = "Conversation so far: "


@dataclass(frozen=True)
class WindowAccounting:
    """Exact token accounting before a model call.

    Ceiling semantics (defined once and enforced everywhere):
        total_reserved_usage = input_tokens + completion_reserve
        free_tokens = context_ceiling - total_reserved_usage
        fits = (total_reserved_usage <= context_ceiling)
    """
    tokenizer: str
    context_ceiling: int
    completion_reserve: int
    system_tokens: int
    summary_tokens: int
    history_tokens: int
    input_tokens: int
    total_reserved_usage: int
    free_tokens: int
    fits: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class EvictionDecision:
    turn_index: int
    roles: list[str]
    tokens_freed: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FitResult:
    messages: list[dict[str, str]]
    kept_history: list[dict[str, str]]
    evicted_history: list[dict[str, str]]
    eviction_log: list[EvictionDecision]
    accounting: WindowAccounting

    def to_dict(self) -> dict[str, Any]:
        return {
            "messages": self.messages,
            "kept_history": self.kept_history,
            "evicted_history": self.evicted_history,
            "eviction_log": [e.to_dict() for e in self.eviction_log],
            "accounting": self.accounting.to_dict(),
        }


def validate_limits(context_ceiling: int, completion_reserve: int) -> None:
    if context_ceiling <= 0:
        raise InvalidBudgetError(f"context_ceiling must be > 0, got {context_ceiling}")
    if completion_reserve < 0:
        raise InvalidBudgetError(f"completion_reserve must be >= 0, got {completion_reserve}")
    if completion_reserve >= context_ceiling:
        raise InvalidBudgetError(
            f"completion_reserve ({completion_reserve}) must be strictly less than "
            f"context_ceiling ({context_ceiling})"
        )


def build_head_messages(system: str, summary: str = "") -> list[dict[str, str]]:
    head: list[dict[str, str]] = [{"role": "system", "content": system}]
    if summary.strip():
        head.append({"role": "system", "content": f"{SUMMARY_PREFIX}{summary.strip()}"})
    return head


def compute_accounting(
    system: str,
    history: Sequence[dict[str, str]],
    *,
    summary: str = "",
    context_ceiling: int = 8000,
    completion_reserve: int = 800,
    tokenizer: Tokenizer | None = None,
) -> WindowAccounting:
    """Task 1: Compute used/free tokens for system + summary + history + completion reserve."""
    validate_limits(context_ceiling, completion_reserve)
    tok = tokenizer or get_tokenizer("deterministic")

    sys_msg = {"role": "system", "content": system}
    system_tokens = tok.count_message(sys_msg)

    summary_tokens = 0
    if summary.strip():
        sum_msg = {"role": "system", "content": f"{SUMMARY_PREFIX}{summary.strip()}"}
        summary_tokens = tok.count_message(sum_msg)

    history_tokens = tok.count_messages(history)
    input_tokens = system_tokens + summary_tokens + history_tokens
    total_reserved_usage = input_tokens + completion_reserve
    free_tokens = context_ceiling - total_reserved_usage

    return WindowAccounting(
        tokenizer=tok.name,
        context_ceiling=context_ceiling,
        completion_reserve=completion_reserve,
        system_tokens=system_tokens,
        summary_tokens=summary_tokens,
        history_tokens=history_tokens,
        input_tokens=input_tokens,
        total_reserved_usage=total_reserved_usage,
        free_tokens=free_tokens,
        fits=total_reserved_usage <= context_ceiling,
    )


def _group_into_turns(history: Sequence[dict[str, str]]) -> list[list[dict[str, str]]]:
    """Group user+assistant pairs into atomic turn units so we don't leave broken half-turns."""
    turns: list[list[dict[str, str]]] = []
    i = 0
    n = len(history)
    while i < n:
        msg = history[i]
        if msg.get("role") == "user" and i + 1 < n and history[i + 1].get("role") == "assistant":
            turns.append([msg, history[i + 1]])
            i += 2
        else:
            turns.append([msg])
            i += 1
    return turns


def fit_sliding_window(
    system: str,
    history: Sequence[dict[str, str]],
    *,
    summary: str = "",
    context_ceiling: int = 8000,
    completion_reserve: int = 800,
    tokenizer: Tokenizer | None = None,
    keep_turns_atomic: bool = True,
) -> FitResult:
    """Task 2: Evict oldest complete turns until the request fits; never evict system prompt."""
    validate_limits(context_ceiling, completion_reserve)
    tok = tokenizer or get_tokenizer("deterministic")

    head = build_head_messages(system, summary)
    head_tokens = tok.count_messages(head)
    if head_tokens + completion_reserve > context_ceiling:
        raise ContextBudgetExceededError(
            f"Protected system/summary ({head_tokens} tokens) + reserve ({completion_reserve}) "
            f"= {head_tokens + completion_reserve} exceeds hard ceiling ({context_ceiling})"
        )

    units = _group_into_turns(history) if keep_turns_atomic else [[m] for m in history]
    kept_units: list[list[dict[str, str]]] = []
    evicted_units: list[tuple[int, list[dict[str, str]]]] = []

    running_history_tokens = 0
    evicting = False
    for idx in range(len(units) - 1, -1, -1):
        unit = units[idx]
        unit_tokens = tok.count_messages(unit)
        if not evicting and (head_tokens + running_history_tokens + unit_tokens + completion_reserve <= context_ceiling):
            kept_units.insert(0, unit)
            running_history_tokens += unit_tokens
        else:
            evicting = True
            evicted_units.insert(0, (idx, unit))

    kept_history = [m for unit in kept_units for m in unit]
    evicted_history = [m for _, unit in evicted_units for m in unit]

    eviction_log = [
        EvictionDecision(
            turn_index=idx,
            roles=[m.get("role", "unknown") for m in unit],
            tokens_freed=tok.count_messages(unit),
            reason=f"Oldest turn evicted to stay within ceiling {context_ceiling} (reserve {completion_reserve})",
        )
        for idx, unit in evicted_units
    ]

    accounting = compute_accounting(
        system,
        kept_history,
        summary=summary,
        context_ceiling=context_ceiling,
        completion_reserve=completion_reserve,
        tokenizer=tok,
    )
    assert accounting.fits, "Invariant violated: fitted window exceeded hard ceiling"

    return FitResult(
        messages=head + kept_history,
        kept_history=kept_history,
        evicted_history=evicted_history,
        eviction_log=eviction_log,
        accounting=accounting,
    )
