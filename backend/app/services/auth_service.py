"""Authentication, demo user seeding, and FastAPI RBAC dependency helpers."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.auth import RoleName, decode_access_token, hash_password
from app.db import get_db
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)


def seed_default_users(db: Session) -> None:
    """Idempotently seed demo role accounts (admin, operator, viewer) when enabled."""
    if not settings.seed_demo_users:
        return

    defaults: list[tuple[str, str, RoleName, str]] = [
        ("admin", "Platform Administrator", "admin", settings.demo_admin_password),
        ("operator", "Context Window Operator", "operator", settings.demo_operator_password),
        ("viewer", "Read-Only Auditor", "viewer", settings.demo_viewer_password),
    ]
    created = False
    for username, full_name, role, password in defaults:
        existing = db.scalar(select(User).where(User.username == username))
        if existing is None:
            db.add(
                User(
                    username=username,
                    full_name=full_name,
                    role=role,
                    password_hash=hash_password(password),
                    is_active=True,
                )
            )
            created = True
    if created:
        db.commit()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        claims = decode_access_token(credentials.credentials, secret_key=settings.auth_secret_key)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired token: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.get(User, claims["sub"])
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is missing or inactive.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_roles(*allowed_roles: RoleName) -> Callable[..., User]:
    """Dependency factory enforcing role-based access on API routes."""
    allowed_set = set(allowed_roles)

    def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_set:
            roles_str = ", ".join(sorted(allowed_set))
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions for role '{user.role}'. Required role: {roles_str}.",
            )
        return user

    return _checker
