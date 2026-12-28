"""Typed domain exceptions for Context Window management and guardrails."""
from __future__ import annotations


class ContextWindowError(Exception):
    """Base exception for all context-window domain errors."""
    category: str = "domain_error"


class InvalidBudgetError(ContextWindowError):
    """Raised when context ceiling, reserve, or summary budget is invalid."""
    category: str = "invalid_budget"


class ContextBudgetExceededError(ContextWindowError):
    """Raised when even the protected system prompt + reserve exceeds the hard ceiling."""
    category: str = "budget_exceeded"


class StepLimitExceededError(ContextWindowError):
    """Raised when a workflow or loop reaches its configured hard step cap."""
    category: str = "step_limit_exceeded"


class ProviderTimeoutError(ContextWindowError):
    """Raised when a model or summarizer call exceeds its per-call timeout."""
    category: str = "timeout"


class TransientProviderError(ContextWindowError):
    """Raised on transient provider failures eligible for capped retry."""
    category: str = "transient_error"


class OutputValidationError(ContextWindowError):
    """Raised when model or summarizer output fails validation and is quarantined."""
    category: str = "output_quarantined"
