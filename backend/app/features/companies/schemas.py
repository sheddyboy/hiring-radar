import re
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.features.companies.domains import canonical_domain

Status = Literal["new", "researching", "monitoring", "priority", "excluded", "archived"]
# Statuses an uploaded company list may start in.
ImportStatus = Literal["new", "researching", "monitoring", "priority"]
AddedBy = Literal["ai", "user"]
AliasKind = Literal["brand", "subsidiary", "redirect"]
SourceType = Literal["website", "news", "search", "companies_house", "ats"]

# ATS providers a consultant can set by hand; matches the keys of SOURCES.
AtsProvider = Literal["greenhouse", "lever", "ashby", "teamtailor", "workable"]
# A company's own refresh schedule; "default" follows its projects'. Kept in
# step with schedules.rules.COMPANY_REFRESH_FREQUENCIES and the table check.
CompanyRefreshFrequency = Literal[
    "default", "every_2_hours", "every_4_hours", "every_12_hours", "daily"
]

# Evidence is a short extract plus a link, never a page copy.
MAX_EXTRACT = 500
# ATS board slugs are short url-safe names; anything else never reaches a URL.
BOARD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


class CompanyIn(BaseModel):
    # What discovery or a consultant knows about a company. domain accepts any
    # URL or host and is stored as the canonical registrable domain.
    name: str = Field(min_length=1, max_length=300)
    domain: str = Field(min_length=1, max_length=300)
    website: str | None = None
    linkedin_url: str | None = None
    hq_location: str | None = None
    sector: str | None = None
    summary: str | None = Field(default=None, max_length=2000)
    size_band: str | None = None
    funding_note: str | None = None
    funding_stage: str | None = None
    funding_date: date | None = None
    operating_geographies: list[str] | None = None
    companies_house_number: str | None = None
    careers_url: str | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        name = " ".join(value.split())
        if not name:
            raise ValueError("Company name is empty")
        return name

    @field_validator("domain")
    @classmethod
    def clean_domain(cls, value: str) -> str:
        return canonical_domain(value)


class CompanyOut(BaseModel):
    id: UUID
    org_id: UUID
    name: str
    domain: str
    website: str | None
    linkedin_url: str | None
    hq_location: str | None
    sector: str | None
    summary: str | None
    size_band: str | None
    funding_note: str | None
    funding_stage: str | None
    funding_date: date | None
    operating_geographies: list[str] | None
    companies_house_number: str | None
    careers_url: str | None
    ats_provider: str | None
    ats_board: str | None
    # 'consultant', 'detected' or 'probed'; null when there is no board.
    ats_origin: str | None = None
    field_sources: dict[str, str]
    enriched_at: datetime | None
    refresh_frequency: CompanyRefreshFrequency = "default"
    # When a refresh run last reached it, whatever it found.
    last_refreshed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CompanyRefreshUpdate(BaseModel):
    refresh_frequency: CompanyRefreshFrequency


class CompanyAtsUpdate(BaseModel):
    # A board a consultant spotted by hand. Both null clears it, so the next
    # refresh detects and probes again.
    ats_provider: AtsProvider | None
    ats_board: str | None

    @field_validator("ats_board")
    @classmethod
    def check_board(cls, value: str | None) -> str | None:
        if value is not None and not BOARD_RE.match(value.strip()):
            raise ValueError("Invalid ATS board")
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def both_or_neither(self) -> "CompanyAtsUpdate":
        if (self.ats_provider is None) != (self.ats_board is None):
            raise ValueError("Set both ats_provider and ats_board, or neither")
        return self


class FitReason(BaseModel):
    # One reason behind a fit score, with the evidence link that supports it.
    reason: str
    evidence_url: str | None = None


class ReviewFlag(BaseModel):
    # Something a consultant should check: Exa contradicting itself, or a
    # possible duplicate. values holds both sides; source_urls back them.
    code: str
    detail: str
    values: dict[str, Any] = {}
    source_urls: list[str] = []


class ProjectCompanyOut(CompanyOut):
    # A company as it sits in one project.
    project_id: UUID
    status: Status
    fit_score: int | None
    fit_reasons: list[FitReason]
    review_flags: list[ReviewFlag] = []
    added_by: AddedBy
    approved_by: UUID | None
    added_at: datetime
    status_updated_at: datetime


class ProjectCompanyUpdate(BaseModel):
    status: Status


class EvidenceIn(BaseModel):
    source_url: str = Field(min_length=1)
    source_type: SourceType
    extract: str = Field(min_length=1)
    published_at: datetime | None = None

    @field_validator("extract")
    @classmethod
    def shorten(cls, value: str) -> str:
        return value.strip()[:MAX_EXTRACT]


class EvidenceOut(EvidenceIn):
    id: UUID
    company_id: UUID
    retrieved_at: datetime


class AliasOut(BaseModel):
    alias_domain: str
    kind: AliasKind


class AliasIn(BaseModel):
    # A brand or subsidiary domain a consultant knows belongs to the company.
    # 'redirect' aliases are only ever written by the system.
    alias_domain: str = Field(min_length=1, max_length=300)
    kind: Literal["brand", "subsidiary"]

    @field_validator("alias_domain")
    @classmethod
    def clean_domain(cls, value: str) -> str:
        return canonical_domain(value)


class CompanyDetail(CompanyOut):
    aliases: list[AliasOut]
    evidence: list[EvidenceOut]
    # Its own schedule: when it is next due ("due" means at the next check),
    # null when it follows its projects or no active project monitors it.
    refresh_state: str
    next_refresh_at: datetime | None


# An uploaded CSV is posted as text; about 1 MB covers 1000 rows comfortably.
MAX_IMPORT_CHARS = 1_000_000


class CompanyImport(BaseModel):
    csv: str = Field(min_length=1, max_length=MAX_IMPORT_CHARS)
    status: ImportStatus = "new"


class ImportSkip(BaseModel):
    # row is the spreadsheet row, counting the header as row 1.
    row: int
    value: str
    reason: str


class ImportResult(BaseModel):
    added: int
    already_in_project: int
    excluded: int
    skipped: list[ImportSkip]
    # An enrich run was queued for the added companies. False when none were
    # added, or one is already active (its default selection catches up).
    enrich_queued: bool = False
