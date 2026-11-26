from datetime import date, datetime
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.features.candidates.schemas import CandidatePickOut
from app.features.contacts.schemas import ContactOut
from app.features.opportunities.checks import MAX_ROLE_CHARS, clean_role
from app.features.outreach.schemas import DraftOut
from app.features.replies.schemas import ReplyOut
from app.features.tasks.schemas import TaskOut

Stage = Literal["open", "contacted", "engaged", "meeting", "nurture", "won", "lost"]
Confidence = Literal["high", "medium", "low"]


class OpportunityCreate(BaseModel):
    # Pursue one vacancy or one signal, never both.
    vacancy_id: UUID | None = None
    signal_id: UUID | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> Self:
        if (self.vacancy_id is None) == (self.signal_id is None):
            raise ValueError("Give exactly one of vacancy_id and signal_id")
        return self


class OpportunityUpdate(BaseModel):
    hiring_manager_role: str | None = Field(None, max_length=MAX_ROLE_CHARS * 2)
    stage: Stage | None = None

    @field_validator("hiring_manager_role")
    @classmethod
    def role_only(cls, value: str | None) -> str | None:
        if value is None:
            return None
        role = clean_role(value)
        if role is None:
            limit = f"up to {MAX_ROLE_CHARS} characters"
            raise ValueError(f"A job title of {limit}, with no email or link")
        return role

    @model_validator(mode="after")
    def something(self) -> Self:
        if self.hiring_manager_role is None and self.stage is None:
            raise ValueError("Nothing to change")
        return self


class OpportunityOut(BaseModel):
    id: UUID
    project_id: UUID
    company_id: UUID
    company_name: str
    company_domain: str
    vacancy_id: UUID | None
    vacancy_title: str | None
    vacancy_status: str | None
    vacancy_url: str | None
    signal_id: UUID | None
    signal_kind: str | None
    signal_summary: str | None
    signal_published_at: datetime | None
    stage: Stage
    hiring_manager_role: str | None
    hiring_manager_reason: str | None
    hiring_manager_confidence: Confidence | None
    hiring_manager_alternatives: list[str]
    hiring_manager_source: Literal["llm", "consultant"] | None
    contact_id: UUID | None = None
    # Marked by hand until slice 34 reads replies.
    replied_at: datetime | None = None
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime


class OpportunityEventOut(BaseModel):
    # One step on the timeline. actor_id null means a run did it.
    id: int
    kind: str
    data: dict[str, Any]
    actor_id: UUID | None
    actor_name: str | None
    created_at: datetime


class OpportunityDetail(OpportunityOut):
    # The company facts the hiring-manager guess used, plus the timeline.
    company_sector: str | None
    company_size_band: str | None
    company_funding_stage: str | None
    # The same funding the company page shows (note, else stage and month).
    company_funding_note: str | None = None
    company_funding_date: date | None = None
    events: list[OpportunityEventOut]
    # The person holding the role; null unless people features are allowed.
    contact: ContactOut | None = None
    # Why nobody at the company may be contacted (do-not-contact or
    # restricted), shown as a warning; null when fine or not allowed.
    contact_blocked: str | None = None
    # The candidate outreach leads with; null unless people features are on.
    candidate: CandidatePickOut | None = None
    # The unsent first email; null unless people features are on.
    draft: DraftOut | None = None
    # Follow-up and call tasks, and the follow-up emails, oldest first (slice
    # 33); empty unless people features are on.
    tasks: list[TaskOut] = []
    follow_ups: list[DraftOut] = []
    # Pasted replies, newest first (slice 34); empty unless people features are on.
    replies: list[ReplyOut] = []
