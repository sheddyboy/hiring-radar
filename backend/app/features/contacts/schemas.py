from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ContactOut(BaseModel):
    # A person at a company. Only returned when people features are allowed.
    id: UUID
    company_id: UUID
    full_name: str
    job_title: str
    email: str
    source: str
    # Asked not to be emailed again (slice 33).
    unsubscribed_at: datetime | None = None
    created_at: datetime


class ContactChoice(BaseModel):
    # null unlinks the opportunity's contact.
    contact_id: UUID | None


class LookupOut(BaseModel):
    # The opportunity's contact after the lookup, and everyone it found.
    contact: ContactOut | None
    found: list[ContactOut]
