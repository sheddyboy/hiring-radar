from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.features.signals.shapes import SignalKind


class SignalOut(BaseModel):
    id: UUID
    company_id: UUID
    kind: SignalKind
    summary: str
    published_at: datetime
    source_url: str
    created_at: datetime


class ProjectSignalOut(SignalOut):
    # The project's view: whose news it is and whether a relevant role is open.
    company_name: str
    company_status: str
    relevant_roles: int
