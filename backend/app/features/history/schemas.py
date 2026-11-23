from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class AuditEntryOut(BaseModel):
    # One user change from audit_log. actor_name is null for system changes.
    id: UUID
    entity: str
    entity_id: UUID
    action: str
    actor_id: UUID | None
    actor_name: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    created_at: datetime


class VacancyEventOut(BaseModel):
    # One step in a vacancy's life. actor_id null means a refresh did it.
    id: int
    kind: str
    data: dict[str, Any]
    actor_id: UUID | None
    actor_name: str | None
    created_at: datetime
