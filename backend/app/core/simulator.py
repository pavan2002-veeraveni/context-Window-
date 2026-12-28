"""Deterministic local model simulator and optional env-only external provider adapter."""
from __future__ import annotations

import os
import re
from typing import Sequence

from app.core.errors import TransientProviderError
from app.core.guardrails import call_with_timeout_and_retry, validate_model_output
from app.core.tracer import TraceRecorder

LOCAL_MODEL_ID = "local-deterministic-simulator-v1"


def local_deterministic_complete(messages: Sequence[dict[str, str]]) -> str:
    """Deterministic local simulator that answers strictly from the fitted context window.

    Never pretends to be an external LLM. Looks only at messages currently present in
    the fitted window (system prompt + rolling summary note + kept history).
    """
    if not messages:
        return "UNKNOWN: No context provided."

    last_user = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            last_user = m.get("content", "")
            break

    corpus = "\n".join(m.get("content", "") for m in messages[:-1])
    # Check if the user is asking for a specific fact key (e.g. "What is the PROJECT?")
    for key in ("PROJECT", "DEADLINE", "BUDGET", "OWNER", "REGION", "SLA", "CODE"):
        if key.lower() in last_user.lower():
            pattern = re.compile(rf"{key}\s*[:=-]\s*([^.|\n;]+)", re.IGNORECASE)
            matches = pattern.findall(corpus)
            if matches:
                return f"{key}: {matches[-1].strip()}"
            return f"{key}: UNKNOWN (not present in current context window)"

    return f"ACK ({LOCAL_MODEL_ID}): Processed {len(messages)} context messages."


def call_model(
    messages: Sequence[dict[str, str]],
    *,
    mode: str = "local",
    timeout_s: float = 5.0,
    max_retries: int = 3,
    tracer: TraceRecorder | None = None,
    token_accounting: dict | None = None,
) -> tuple[str, str]:
    """Invoke either the deterministic local simulator or an optional env-configured provider.

    Returns (validated_response_text, model_label).
    """
    if mode == "external":
        api_key = os.getenv("PROVIDER_API_KEY", "").strip()
        api_url = os.getenv("PROVIDER_API_URL", "").strip()
        if not api_key or not api_url:
            raise TransientProviderError(
                "External provider mode requested, but PROVIDER_API_KEY / PROVIDER_API_URL "
                "are not set in environment variables."
            )

        def _http_call() -> str:
            import httpx  # type: ignore

            model_name = os.getenv("PROVIDER_MODEL", "gpt-4o-mini")
            resp = httpx.post(
                api_url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": model_name, "messages": list(messages)},
                timeout=timeout_s,
            )
            if resp.status_code >= 500 or resp.status_code == 429:
                raise TransientProviderError(f"Provider HTTP {resp.status_code}")
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]

        raw = call_with_timeout_and_retry(
            _http_call,
            operation="external_provider_call",
            timeout_s=timeout_s,
            max_retries=max_retries,
            tracer=tracer,
            token_accounting=token_accounting,
        )
        validated = validate_model_output(raw, operation="external_output_validation", tracer=tracer)
        return validated, os.getenv("PROVIDER_MODEL", "external-provider")

    # Default: deterministic local simulator
    raw = call_with_timeout_and_retry(
        lambda: local_deterministic_complete(messages),
        operation="local_model_call",
        timeout_s=timeout_s,
        max_retries=max_retries,
        tracer=tracer,
        token_accounting=token_accounting,
    )
    validated = validate_model_output(raw, operation="local_output_validation", tracer=tracer)
    return validated, LOCAL_MODEL_ID
