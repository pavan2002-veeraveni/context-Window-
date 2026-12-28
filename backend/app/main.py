"""FastAPI application entrypoint."""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import router as v1_router
from app.config import settings
from app.db import Base, SessionLocal, engine
from app.services.auth_service import seed_default_users


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Ensure tables exist in SQLite demo mode and on Vercel serverless cold start
    # (PostgreSQL Docker/CI deployments continue to use Alembic migrations).
    if settings.database_url.startswith("sqlite") or os.getenv("VERCEL"):
        Base.metadata.create_all(bind=engine)

    # Idempotently seed demo role accounts (admin, operator, viewer) when enabled.
    if settings.seed_demo_users:
        db = SessionLocal()
        try:
            seed_default_users(db)
        except Exception:
            # Allow app to start gracefully if migrations have not run yet (e.g. cold probe).
            db.rollback()
        finally:
            db.close()
    yield


app = FastAPI(
    title="Context Window Full Stack API",
    version="2.0.0",
    description="Topic 2 — Implement Context Window in Code with Role-Based Access Control (Admin, Operator, Viewer)",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(v1_router)
