"""FastAPI application entrypoint."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import router as v1_router
from app.config import settings
from app.db import Base, engine

app = FastAPI(
    title="Context Window Full Stack API",
    version="1.0.0",
    description="Topic 2 — Implement Context Window in Code (Windowing, Eviction, Rolling Summary, Overflow, Quality Delta)",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    # Ensure tables exist when running in lightweight SQLite demo mode;
    # PostgreSQL deployments use Alembic migrations.
    if settings.database_url.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)


app.include_router(v1_router)
