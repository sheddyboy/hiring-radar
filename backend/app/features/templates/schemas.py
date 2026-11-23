from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints

from app.features.projects.schemas import ProjectCriteria

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class TemplateCreate(BaseModel):
    name: Name
    criteria: ProjectCriteria


class TemplateUpdate(BaseModel):
    # Rename, replace the criteria whole, or both.
    name: Name | None = None
    criteria: ProjectCriteria | None = None


class TemplateOut(BaseModel):
    id: UUID
    name: str
    criteria: ProjectCriteria
    created_by: UUID
    created_by_name: str
    created_at: datetime
    updated_at: datetime
