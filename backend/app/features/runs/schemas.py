from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

Status = Literal["queued", "running", "done", "failed", "cancelled"]


class RunCreate(BaseModel):
    project_id: UUID
    kind: str = Field(min_length=1, max_length=50)
    payload: dict[str, Any] = {}


class RunOut(BaseModel):
    id: UUID
    org_id: UUID
    project_id: UUID
    created_by: UUID | None
    kind: str
    status: Status
    payload: dict[str, Any]
    stats: dict[str, Any]
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
