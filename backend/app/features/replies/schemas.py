from datetime import date, datetime, timedelta
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.features.replies.effects import is_reply, new_stage, resume_on
from app.features.replies.shapes import ReplyClassName

MAX_BODY = 5000
MAX_AGE_DAYS = 60


class ReplyIn(BaseModel):
    body: str = Field(min_length=2, max_length=MAX_BODY)
    received_on: date | None = None

    @model_validator(mode="after")
    def recent(self) -> Self:
        today = date.today()
        if self.received_on and not (
            today - timedelta(days=MAX_AGE_DAYS) <= self.received_on <= today
        ):
            raise ValueError("The received date must be in the last 60 days")
        return self


class ExampleReply(BaseModel):
    # A fictional reply for the demo's "Use an example" menu.
    key: str
    label: str
    company: str
    text: str


class ClassIn(BaseModel):
    reply_class: ReplyClassName


class ReplyOut(BaseModel):
    # One pasted reply and what its class did. People features only.
    id: UUID
    opportunity_id: UUID
    body: str
    received_on: date
    reply_class: ReplyClassName | None
    confidence: Literal["high", "medium", "low"] | None
    reason: str | None
    next_step: str | None
    return_on: date | None
    referral_role: str | None
    source: Literal["llm", "consultant"] | None
    stage_before: str | None
    stage_after: str | None
    stopped_tasks: int
    paused_until: date | None
    classified_at: datetime | None
    created_at: datetime


def reply_out(row: dict) -> ReplyOut:
    cls = row["class"]
    before = row.get("stage_before")
    return ReplyOut(
        **{k: row[k] for k in ReplyOut.model_fields if k in row},
        reply_class=cls,
        stage_after=new_stage(cls, before) if cls and before else None,
        stopped_tasks=len(row.get("stopped_task_ids") or []) if is_reply(cls) else 0,
        paused_until=(
            resume_on(row["return_on"], row["received_on"])
            if cls == "out_of_office"
            else None
        ),
    )
