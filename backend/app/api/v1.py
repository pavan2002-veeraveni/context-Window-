"""Versioned REST API (/api/v1) with Role-Based Access Control (admin, operator, viewer)."""
from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session, selectinload

from app.api.auth import router as auth_router
from app.config import settings
from app.core.context import compute_accounting, fit_sliding_window, validate_limits
from app.core.errors import ContextWindowError, InvalidBudgetError
from app.core.summarizer import fit_with_rolling_summary
from app.core.tokens import get_tokenizer
from app.db import check_db_ready, get_db
from app.models import AssessmentRun, Conversation, TraceRecord, Turn, User
from app.schemas import (
    AssessmentRunOut,
    ConversationCreate,
    ConversationOut,
    ConversationUpdateLimits,
    RunStartRequest,
    TurnCreate,
    TurnOut,
    WindowFitRequest,
)
from app.services.auth_service import require_roles
from app.services.run_service import execute_assessment_run

router = APIRouter(prefix="/api/v1", tags=["v1"])
router.include_router(auth_router)


# ---------------------------------------------------------------------------
# Public health & readiness probes (required by Docker / K8s / CI)
# ---------------------------------------------------------------------------
@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "context-window-backend"}


@router.get("/ready")
def ready() -> dict[str, Any]:
    db_ok = check_db_ready()
    if not db_ok:
        raise HTTPException(status_code=503, detail="Database not ready")
    tok = get_tokenizer(settings.tokenizer_kind)
    return {"status": "ready", "database": "connected", "tokenizer": tok.name}


# ---------------------------------------------------------------------------
# Conversations & Windowing (write: admin/operator | read: all roles)
# ---------------------------------------------------------------------------
@router.post("/conversations", response_model=ConversationOut, status_code=201)
def create_conversation(
    payload: ConversationCreate,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> Conversation:
    try:
        validate_limits(payload.context_ceiling, payload.completion_reserve)
    except ContextWindowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    conv = Conversation(
        title=payload.title,
        system_prompt=payload.system_prompt,
        context_ceiling=payload.context_ceiling,
        completion_reserve=payload.completion_reserve,
        summary_max_tokens=payload.summary_max_tokens,
        created_by=current_user.id,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    db: Session = Depends(get_db),
) -> list[Conversation]:
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.turns))
        .order_by(desc(Conversation.updated_at))
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(stmt).all())


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(
    conversation_id: str,
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    db: Session = Depends(get_db),
) -> Conversation:
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.turns))
        .where(Conversation.id == conversation_id)
    )
    conv = db.scalars(stmt).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.patch("/conversations/{conversation_id}/limits", response_model=ConversationOut)
def update_limits(
    conversation_id: str,
    payload: ConversationUpdateLimits,
    _user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> Conversation:
    try:
        validate_limits(payload.context_ceiling, payload.completion_reserve)
    except ContextWindowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    conv.context_ceiling = payload.context_ceiling
    conv.completion_reserve = payload.completion_reserve
    conv.summary_max_tokens = payload.summary_max_tokens
    db.commit()
    db.refresh(conv)
    return conv


@router.post("/conversations/{conversation_id}/turns", response_model=TurnOut, status_code=201)
def append_turn(
    conversation_id: str,
    payload: TurnCreate,
    _user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> Turn:
    conv = db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    tok = get_tokenizer(settings.tokenizer_kind)
    max_seq = db.scalar(select(func.max(Turn.sequence_no)).where(Turn.conversation_id == conv.id)) or 0
    next_seq = int(max_seq) + 1
    turn = Turn(
        conversation_id=conv.id,
        sequence_no=next_seq,
        role=payload.role,
        content=payload.content,
        token_count=tok.count_message({"role": payload.role, "content": payload.content}),
    )
    db.add(turn)
    db.commit()
    db.refresh(turn)
    return turn


@router.post("/window/fit")
def fit_window(
    payload: WindowFitRequest,
    _user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.turns))
        .where(Conversation.id == payload.conversation_id)
    )
    conv = db.scalars(stmt).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    ceiling = payload.context_ceiling if payload.context_ceiling is not None else conv.context_ceiling
    reserve = payload.completion_reserve if payload.completion_reserve is not None else conv.completion_reserve
    summary_max = payload.summary_max_tokens if payload.summary_max_tokens is not None else conv.summary_max_tokens
    tok = get_tokenizer(settings.tokenizer_kind)

    history = [{"role": t.role, "content": t.content} for t in conv.turns]
    try:
        raw_accounting = compute_accounting(
            conv.system_prompt,
            history,
            summary=conv.rolling_summary,
            context_ceiling=ceiling,
            completion_reserve=reserve,
            tokenizer=tok,
        )
        if payload.use_rolling_summary:
            res = fit_with_rolling_summary(
                conv.system_prompt,
                history,
                existing_summary=conv.rolling_summary,
                context_ceiling=ceiling,
                completion_reserve=reserve,
                summary_max_tokens=summary_max,
                tokenizer=tok,
            )
            conv.rolling_summary = res.updated_summary
            db.commit()
            return {
                "raw_accounting": raw_accounting.to_dict(),
                "fitted": res.fit_result.to_dict(),
                "rolling_summary": res.updated_summary,
                "system_prompt": conv.system_prompt,
            }
        fit = fit_sliding_window(
            conv.system_prompt,
            history,
            summary="",
            context_ceiling=ceiling,
            completion_reserve=reserve,
            tokenizer=tok,
        )
        return {
            "raw_accounting": raw_accounting.to_dict(),
            "fitted": fit.to_dict(),
            "rolling_summary": "",
            "system_prompt": conv.system_prompt,
        }
    except InvalidBudgetError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ContextWindowError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Assessment Runs & Traces (start: admin/operator | read/export: all roles)
# ---------------------------------------------------------------------------
@router.post("/runs", response_model=AssessmentRunOut, status_code=202)
def start_run(
    payload: RunStartRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> AssessmentRun:
    try:
        validate_limits(payload.context_ceiling, payload.completion_reserve)
    except ContextWindowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    tok = get_tokenizer(settings.tokenizer_kind)
    run = AssessmentRun(
        task_name=payload.task,
        status="queued",
        tokenizer_name=tok.name,
        config_json=payload.model_dump(),
        result_json={},
        created_by=current_user.id,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    if os.getenv("VERCEL"):
        # Execute synchronously in serverless environments so the function does not freeze mid-run.
        execute_assessment_run(run.id, payload.task, payload.model_dump())
        db.refresh(run)
    else:
        background_tasks.add_task(execute_assessment_run, run.id, payload.task, payload.model_dump())
    return run


@router.get("/runs", response_model=list[AssessmentRunOut])
def list_runs(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    db: Session = Depends(get_db),
) -> list[AssessmentRun]:
    stmt = select(AssessmentRun).order_by(desc(AssessmentRun.created_at)).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


@router.get("/runs/{run_id}", response_model=AssessmentRunOut)
def get_run(
    run_id: str,
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    db: Session = Depends(get_db),
) -> AssessmentRun:
    run = db.get(AssessmentRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.get("/runs/{run_id}/traces")
def list_run_traces(
    run_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    run = db.get(AssessmentRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    stmt = (
        select(TraceRecord)
        .where(TraceRecord.run_id == run_id)
        .order_by(TraceRecord.created_at)
        .limit(limit)
        .offset(offset)
    )
    records = list(db.scalars(stmt).all())
    return {
        "run_id": run_id,
        "task_name": run.task_name,
        "count": len(records),
        "events": [r.payload_json for r in records],
    }


@router.get("/runs/{run_id}/export")
def export_run_trace(
    run_id: str,
    _user: User = Depends(require_roles("admin", "operator", "viewer")),
    db: Session = Depends(get_db),
) -> JSONResponse:
    run = db.get(AssessmentRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    stmt = select(TraceRecord).where(TraceRecord.run_id == run_id).order_by(TraceRecord.created_at)
    records = list(db.scalars(stmt).all())
    payload = {
        "run_id": run.id,
        "task_name": run.task_name,
        "status": run.status,
        "tokenizer": run.tokenizer_name,
        "config": run.config_json,
        "event_count": len(records),
        "events": [r.payload_json for r in records],
    }
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="trace-{run.id}.json"'},
    )
