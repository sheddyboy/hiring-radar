from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.features.signals.schemas import SignalOut

Status = Literal["verified_live", "possibly_live", "closed", "unverified"]
# Project list filter: "open" is verified or possibly live, so manual roles show.
StatusFilter = Status | Literal["open"]
# Project list filter by where roles came from: confirmed is the company's own
# feed or a consultant; search is found by web search only (slice 19).
SourceFilter = Literal["all", "confirmed", "search"]
WorkplaceModel = Literal["onsite", "hybrid", "remote"]
ReviewStatus = Literal["new", "reviewed", "dismissed"]
Seniority = Literal["junior", "mid", "senior", "director", "vp", "executive"]
# The statuses a consultant may give a manual role. Never verified_live.
ManualStatus = Literal["possibly_live", "closed"]


class VacancyOut(BaseModel):
    id: UUID
    org_id: UUID
    company_id: UUID
    source: str
    source_job_id: str
    url: str
    title: str
    location: str | None
    workplace_model: WorkplaceModel | None
    employment_type: str | None
    seniority: str | None
    description_extract: str | None
    posted_at: datetime | None
    first_seen_at: datetime
    last_verified_at: datetime | None
    # Search roles only: when a search last returned it (slice 19).
    last_seen_at: datetime | None = None
    changed_at: datetime
    closes_at: datetime | None
    status: Status
    is_agency_ad: bool
    duplicate_of: UUID | None
    # Fields whose shown value is a consultant's correction, not the feed's.
    corrected_fields: list[str] = []
    created_at: datetime
    updated_at: datetime


class ScoreReason(BaseModel):
    # One reason behind a relevance score, linked to the role's own page.
    reason: str
    evidence_url: str | None = None


# The parts of a relevance score, in the order they are stored and shown.
Dimension = Literal[
    "sector", "role_fit", "location", "seniority", "commercial", "agency_demand"
]
DIMENSIONS: tuple[Dimension, ...] = (
    "sector",
    "role_fit",
    "location",
    "seniority",
    "commercial",
    "agency_demand",
)


class ScoreDimension(BaseModel):
    dimension: Dimension
    score: int = Field(ge=0, le=100)
    reason: str


class ProjectVacancyOut(VacancyOut):
    company_name: str
    project_id: UUID
    relevance_score: int
    score_reasons: list[ScoreReason]
    score_dimensions: list[ScoreDimension] = []
    own_role: bool
    review_status: ReviewStatus
    scored_at: datetime
    # The company's recent news signals: hiring signals for this role.
    signals: list[SignalOut] = []


class CompanyVacancyOut(VacancyOut):
    # Set when the company list is read for a project. relevance_score is null
    # for roles the project has not scored; shown_in_project says whether the
    # project's list shows the role by default.
    relevance_score: int | None = None
    score_reasons: list[ScoreReason] = []
    shown_in_project: bool | None = None


# How a role the project's rules filtered out is marked in score_reasons, so
# counts can tell it from a role the LLM scored low (scoring.filtered_row).
FILTER_REASON = "Excluded by project filter"


class VacancySummaryOut(BaseModel):
    # Open roles in a project: shown by default; hidden, either ruled out by
    # the project's filters (never scored) or scored below min_score; and
    # live roles at monitored companies the next refresh will score.
    shown: int
    ruled_out: int
    below_threshold: int
    awaiting_score: int
    min_score: int


class ProjectVacancyUpdate(BaseModel):
    # Only fields sent are changed; at least one is required.
    review_status: ReviewStatus | None = None
    own_role: bool | None = None

    @model_validator(mode="after")
    def not_empty(self) -> "ProjectVacancyUpdate":
        if self.review_status is None and self.own_role is None:
            raise ValueError("Nothing to update")
        return self


class VacancyCorrection(BaseModel):
    # Only fields sent are corrected; sending the feed's own value drops that
    # correction. status applies to manual roles only.
    title: str | None = Field(default=None, min_length=1, max_length=300)
    location: str | None = Field(default=None, max_length=300)
    workplace_model: WorkplaceModel | None = None
    employment_type: str | None = Field(default=None, max_length=100)
    seniority: Seniority | None = None
    closes_at: datetime | None = None
    status: ManualStatus | None = None

    @model_validator(mode="after")
    def not_empty(self) -> "VacancyCorrection":
        if not self.model_fields_set:
            raise ValueError("Nothing to update")
        if "title" in self.model_fields_set and not self.title:
            raise ValueError("Title can't be blank")
        if "seniority" in self.model_fields_set and self.seniority is None:
            raise ValueError("Seniority can't be blank")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("Status can't be blank")
        return self


class ManualVacancyIn(BaseModel):
    # A role a consultant found by hand. It is never verified_live: only ATS
    # feeds and careers pages can confirm a role is live.
    company_id: UUID
    title: str = Field(min_length=1, max_length=300)
    url: str = Field(max_length=2000)
    location: str | None = Field(default=None, max_length=300)
    workplace_model: WorkplaceModel | None = None
    employment_type: str | None = Field(default=None, max_length=100)
    closes_at: datetime | None = None
    relevance_score: int = Field(default=100, ge=0, le=100)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        title = " ".join(value.split())
        if not title:
            raise ValueError("Title is empty")
        return title

    @field_validator("url")
    @classmethod
    def http_url(cls, value: str) -> str:
        parts = urlsplit(value.strip())
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("URL must start with http:// or https://")
        return value.strip()
