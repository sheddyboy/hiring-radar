from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

TaskStatus = Literal["open", "done", "skipped", "stopped"]


class TaskOut(BaseModel):
    # A follow-up (step 1 or 2) or a call a consultant added (no step).
    id: UUID
    opportunity_id: UUID
    kind: Literal["email", "call"]
    step: int | None
    due_on: date
    status: TaskStatus
    note: str | None
    stop_reason: str | None
    stop_detail: str | None
    stopped_at: datetime | None
    done_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TaskListItem(TaskOut):
    # One row on the Tasks page, with where it belongs.
    project_id: UUID
    company_name: str
    vacancy_title: str | None
    signal_summary: str | None
    contact_title: str | None
    message_id: UUID | None
    message_status: str | None


class CallTaskIn(BaseModel):
    due_on: date
    # The consultant's own reminder; never sent to anyone.
    note: str | None = Field(None, max_length=200)
