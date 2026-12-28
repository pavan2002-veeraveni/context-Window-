"""Structured JSON trace recorder with secret redaction."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SECRET_PATTERNS = [
    re.compile(r'(?i)(api[_-]?key|authorization|bearer|token|secret|password)\s*[:=]\s*[^\s,;\"]+'),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
]


def redact_secrets(value: Any) -> Any:
    """Recursively redact secret-like strings from trace metadata."""
    if isinstance(value, str):
        redacted = value
        for pattern in _SECRET_PATTERNS:
            redacted = pattern.sub("[REDACTED]", redacted)
        return redacted
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if any(s in k.lower() for s in ("api_key", "authorization", "secret", "password", "token_key")):
                out[k] = "[REDACTED]"
            else:
                out[k] = redact_secrets(v)
        return out
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    return value


@dataclass
class TraceEvent:
    timestamp_utc: str
    run_id: str
    operation: str
    attempt: int
    timeout_s: float
    duration_ms: float
    token_accounting: dict[str, Any]
    outcome: str
    failure_category: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return redact_secrets(asdict(self))


class TraceRecorder:
    """In-memory structured trace collector that exports clean JSON."""

    def __init__(self, run_id: str, task_name: str, tokenizer_name: str) -> None:
        self.run_id = run_id
        self.task_name = task_name
        self.tokenizer_name = tokenizer_name
        self.created_at_utc = datetime.now(timezone.utc).isoformat()
        self.events: list[TraceEvent] = []

    def record(
        self,
        operation: str,
        outcome: str,
        *,
        attempt: int = 1,
        timeout_s: float = 0.0,
        duration_ms: float = 0.0,
        token_accounting: dict[str, Any] | None = None,
        failure_category: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> TraceEvent:
        event = TraceEvent(
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
            run_id=self.run_id,
            operation=operation,
            attempt=attempt,
            timeout_s=timeout_s,
            duration_ms=round(duration_ms, 3),
            token_accounting=redact_secrets(token_accounting or {}),
            outcome=outcome,
            failure_category=failure_category,
            metadata=redact_secrets(metadata or {}),
        )
        self.events.append(event)
        return event

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "task_name": self.task_name,
            "tokenizer": self.tokenizer_name,
            "created_at_utc": self.created_at_utc,
            "event_count": len(self.events),
            "events": [e.to_dict() for e in self.events],
        }

    def save_json(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return target
