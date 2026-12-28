"""Pydantic v2 request and response schemas with strict validation and payload limits."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ConversationCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    system_prompt: str = Field(
        default="You are a precise technical assistant. Stay accurate, concise, and faithful to the conversation.",
        min_length=1,
        max_length=10_000,
    )
    context_ceiling: int = Field(default=400, ge=32, le=128_000)
    completion_reserve: int = Field(default=80, ge=0, le=32_000)
    summary_max_tokens: int = Field(default=100, ge=10, le=4_000)


class ConversationUpdateLimits(BaseModel):
    context_ceiling: int = Field(ge=32, le=128_000)
    completion_reserve: int = Field(ge=0, le=32_000)
    summary_max_tokens: int = Field(default=100, ge=10, le=4_000)


class TurnCreate(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)


class TurnOut(BaseModel):
    id: str
    sequence_no: int
    role: str
    content: str
    token_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationOut(BaseModel):
    id: str
    title: str
    system_prompt: str
    rolling_summary: str
    context_ceiling: int
    completion_reserve: int
    summary_max_tokens: int
    created_at: datetime
    updated_at: datetime
    turns: list[TurnOut] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class WindowFitRequest(BaseModel):
    conversation_id: str
    use_rolling_summary: bool = True
    context_ceiling: int | None = Field(default=None, ge=32, le=128_000)
    completion_reserve: int | None = Field(default=None, ge=0, le=32_000)
    summary_max_tokens: int | None = Field(default=None, ge=10, le=4_000)


class RunStartRequest(BaseModel):
    task: Literal["task1", "task2", "task3", "task4", "task5", "guardrails", "all"]
    context_ceiling: int = Field(default=400, ge=64, le=128_000)
    completion_reserve: int = Field(default=80, ge=0, le=32_000)
    summary_max_tokens: int = Field(default=100, ge=10, le=4_000)
    total_turns: int = Field(default=200, ge=10, le=250)


class AssessmentRunOut(BaseModel):
    id: str
    task_name: str
    status: str
    tokenizer_name: str
    config_json: dict[str, Any]
    result_json: dict[str, Any]
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None

    model_config = {"from_attributes": True}
