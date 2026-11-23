from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.features.companies.domains import canonical_domain

Kind = Literal["company", "domain"]
Category = Literal["client", "live_assignment", "do_not_contact", "restricted", "other"]


def normalise_company(value: str) -> str:
    # Keeps display case; discovery compares company names case-insensitively.
    name = " ".join(value.split())
    if not name:
        raise ValueError("Company name is empty")
    return name


class ExclusionCreate(BaseModel):
    kind: Kind
    value: str = Field(min_length=1, max_length=300)
    category: Category = "client"
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def normalise(self) -> Self:
        if self.kind == "domain":
            # Same canonical form as companies, so excluding acme.co.uk
            # also catches careers.acme.co.uk.
            self.value = canonical_domain(self.value)
        else:
            self.value = normalise_company(self.value)
        return self


class ExclusionBulkCreate(BaseModel):
    items: list[ExclusionCreate] = Field(min_length=1, max_length=1000)


class ExclusionOut(BaseModel):
    id: UUID
    org_id: UUID
    kind: Kind
    value: str
    category: Category
    reason: str | None
    created_by: UUID
    created_at: datetime


class BulkResult(BaseModel):
    added: int
    skipped: int
    items: list[ExclusionOut]
