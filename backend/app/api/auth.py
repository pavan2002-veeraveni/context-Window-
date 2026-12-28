"""Authentication & RBAC User Management API router (/api/v1/auth)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import asc, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.auth import (
    create_access_token,
    get_permissions_for_role,
    hash_password,
    verify_password,
)
from app.db import get_db
from app.models import User
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UpdateUserRoleRequest, UserOut
from app.services.auth_service import get_current_user, require_roles

router = APIRouter(prefix="/auth", tags=["auth"])


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        role=user.role,  # type: ignore[arg-type]
        is_active=user.is_active,
        permissions=get_permissions_for_role(user.role),
        created_at=user.created_at,
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    username = payload.username.strip().lower()
    user = db.scalar(select(User).where(User.username == username))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = create_access_token(
        user_id=user.id,
        username=user.username,
        role=user.role,
        secret_key=settings.auth_secret_key,
        ttl_seconds=settings.auth_token_ttl_seconds,
    )
    return TokenResponse(
        access_token=token,
        expires_in=settings.auth_token_ttl_seconds,
        user=_to_user_out(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Self-registration always assigns least-privilege 'viewer' role."""
    username = payload.username.strip().lower()
    existing = db.scalar(select(User).where(User.username == username))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Username is already taken.")

    user = User(
        username=username,
        full_name=payload.full_name.strip(),
        role="viewer",
        password_hash=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(
        user_id=user.id,
        username=user.username,
        role=user.role,
        secret_key=settings.auth_secret_key,
        ttl_seconds=settings.auth_token_ttl_seconds,
    )
    return TokenResponse(
        access_token=token,
        expires_in=settings.auth_token_ttl_seconds,
        user=_to_user_out(user),
    )


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> UserOut:
    return _to_user_out(current_user)


@router.post("/logout")
def logout(current_user: User = Depends(get_current_user)) -> dict[str, str]:
    return {"status": "ok", "message": f"Signed out {current_user.username}."}


@router.get("/users", response_model=list[UserOut])
def list_users(
    _admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    users = list(db.scalars(select(User).order_by(asc(User.created_at))).all())
    return [_to_user_out(u) for u in users]


@router.patch("/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: str,
    payload: UpdateUserRoleRequest,
    admin: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> UserOut:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")

    if target.id == admin.id and payload.role != "admin":
        raise HTTPException(status_code=400, detail="Admins cannot demote their own account.")
    if target.id == admin.id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="Admins cannot deactivate their own account.")

    target.role = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active
    db.commit()
    db.refresh(target)
    return _to_user_out(target)
