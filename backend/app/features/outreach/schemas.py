from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.features.outreach.checks import MAX_BODY, MAX_SUBJECT


class Fact(BaseModel):
    id: str
    kind: str
    text: str


class Flag(BaseModel):
    text: str
    reason: Literal["uncited", "unknown_fact", "not_in_facts", "contact_details"]


Status = Literal["draft", "pending", "rejected", "approved", "sent", "stopped"]


class DraftOut(BaseModel):
    id: UUID
    kind: str
    status: Status
    subject: str
    body: str
    facts: list[Fact]
    flags: list[Flag]
    contact_id: UUID | None
    candidate_id: UUID | None
    edited_at: datetime | None
    submitted_at: datetime | None = None
    decided_at: datetime | None = None
    decision_comment: str | None = None
    sent_at: datetime | None = None
    send_error: str | None = None
    task_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class DraftUpdate(BaseModel):
    subject: str | None = Field(None, max_length=MAX_SUBJECT)
    body: str | None = Field(None, max_length=MAX_BODY)

    @model_validator(mode="after")
    def something(self) -> Self:
        if self.subject is None and self.body is None:
            raise ValueError("Nothing to change")
        return self


class RejectIn(BaseModel):
    # The approver's reason, shown to the author on the draft.
    comment: str = Field(min_length=2, max_length=500)


class QueueItem(BaseModel):
    # One message on the Outreach page, with where it belongs and who it is for.
    id: UUID
    opportunity_id: UUID
    project_id: UUID
    company_name: str
    vacancy_title: str | None
    signal_summary: str | None
    kind: str = "first_touch"
    step: int | None = None
    status: Status
    subject: str
    body: str
    flags: list[Flag]
    contact_name: str | None
    contact_title: str | None
    submitted_by_name: str | None
    submitted_at: datetime | None
    decided_by_name: str | None
    decided_at: datetime | None
    decision_comment: str | None
    sent_at: datetime | None
    send_error: str | None
