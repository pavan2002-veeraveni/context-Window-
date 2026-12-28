"""Environment-only application configuration (no hardcoded production secrets)."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass

# Fallback ephemeral secret generated per process when AUTH_SECRET_KEY is not set.
# For multi-worker or production deployments, always set AUTH_SECRET_KEY in the environment.
_RUNTIME_EPHEMERAL_SECRET = secrets.token_urlsafe(32)


def _normalize_database_url(raw: str) -> str:
    """Normalize provider-supplied PostgreSQL URLs to SQLAlchemy's psycopg v3 dialect."""
    url = raw.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _default_database_url() -> str:
    env_url = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
    if env_url:
        return _normalize_database_url(env_url)
    if os.getenv("VERCEL"):
        return "sqlite:////tmp/context_window.db"
    return "postgresql+psycopg://postgres:postgres@localhost:5432/context_window"


@dataclass(frozen=True)
class Settings:
    database_url: str = _default_database_url()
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
    auth_secret_key: str = os.getenv("AUTH_SECRET_KEY", "").strip() or _RUNTIME_EPHEMERAL_SECRET
    auth_token_ttl_seconds: int = int(os.getenv("AUTH_TOKEN_TTL_SECONDS", "28800"))
    seed_demo_users: bool = os.getenv("SEED_DEMO_USERS", "true").lower() in ("1", "true", "yes")
    demo_admin_password: str = os.getenv("DEMO_ADMIN_PASSWORD", "Admin@1234")
    demo_operator_password: str = os.getenv("DEMO_OPERATOR_PASSWORD", "Operator@1234")
    demo_viewer_password: str = os.getenv("DEMO_VIEWER_PASSWORD", "Viewer@1234")


settings = Settings()
