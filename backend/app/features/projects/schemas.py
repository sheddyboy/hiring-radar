from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Status = Literal["active", "paused", "archived"]
# "default" means the org's setting (see schedules). Discovery is never more
# often than daily; refresh can be every 4 or 12 hours.
SearchFrequency = Literal["default", "daily", "weekly", "manual"]
RefreshFrequency = Literal[
    "default", "every_4_hours", "every_12_hours", "daily", "weekly", "manual"
]
# "default" or HH:MM in UK time.
RUN_TIME_PATTERN = r"^(default|([01][0-9]|2[0-3]):[0-5][0-9])$"
MemberRole = Literal["owner", "collaborator"]
WorkplaceModel = Literal["onsite", "hybrid", "remote"]
Ownership = Literal["founder_owned", "vc_backed", "pe_backed", "public", "subsidiary"]


class ProjectCriteria(BaseModel):
    # Stored as JSONB on projects.criteria; read by discovery and vacancy matching.
    description: str = Field(min_length=1)
    sectors: list[str] = []
    # Country-level geography, e.g. UK; regions narrow it to cities or regions.
    locations: list[str] = []
    regions: list[str] = []
    # Empty means any workplace model.
    workplace_models: list[WorkplaceModel] = []
    company_sizes: list[str] = []
    funding_stages: list[str] = []
    revenue_ranges: list[str] = []
    ownership: list[Ownership] = []
    growth_signals: list[str] = []
    competitors: list[str] = []
    # Role titles and their synonyms; exclude_role_keywords rules titles out.
    target_roles: list[str] = []
    exclude_role_keywords: list[str] = []
    seniority_levels: list[str] = []
    keywords: list[str] = []
    exclude_keywords: list[str] = []
    example_companies: list[str] = []


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1)
    criteria: ProjectCriteria
    target_volume: int = Field(default=100, gt=0)
    search_frequency: SearchFrequency = "default"
    refresh_frequency: RefreshFrequency = "default"
    run_time: str = Field(default="default", pattern=RUN_TIME_PATTERN)


class ProjectUpdate(BaseModel):
    # Criteria is replaced whole, not merged.
    name: str | None = Field(default=None, min_length=1)
    criteria: ProjectCriteria | None = None
    target_volume: int | None = Field(default=None, gt=0)
    search_frequency: SearchFrequency | None = None
    refresh_frequency: RefreshFrequency | None = None
    run_time: str | None = Field(default=None, pattern=RUN_TIME_PATTERN)
    status: Status | None = None


class MemberAdd(BaseModel):
    profile_id: UUID


class MemberOut(BaseModel):
    profile_id: UUID
    full_name: str
    role: MemberRole


class ProjectOut(BaseModel):
    id: UUID
    org_id: UUID
    name: str
    owner_id: UUID
    status: Status
    target_volume: int
    search_frequency: SearchFrequency
    refresh_frequency: RefreshFrequency
    run_time: str
    criteria: ProjectCriteria
    created_at: datetime
    updated_at: datetime
    members: list[MemberOut] = []
