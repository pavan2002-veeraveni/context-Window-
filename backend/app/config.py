"""Environment-only application configuration (no hardcoded secrets)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/context_window",
    )
    cors_origins: tuple[str, ...] = tuple(
        o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()
    )
    tokenizer_kind: str = os.getenv("TOKENIZER_KIND", "auto")
    default_context_ceiling: int = int(os.getenv("DEFAULT_CONTEXT_CEILING", "400"))
    default_completion_reserve: int = int(os.getenv("DEFAULT_COMPLETION_RESERVE", "80"))
    default_summary_max_tokens: int = int(os.getenv("DEFAULT_SUMMARY_MAX_TOKENS", "100"))
    default_max_steps: int = int(os.getenv("DEFAULT_MAX_STEPS", "250"))
    default_timeout_s: float = float(os.getenv("DEFAULT_TIMEOUT_S", "5.0"))
    default_max_retries: int = int(os.getenv("DEFAULT_MAX_RETRIES", "3"))


settings = Settings()
