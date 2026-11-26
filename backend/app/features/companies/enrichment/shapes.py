"""LLM output shapes for enrichment. OpenAI strict structured outputs need every
field required, so optional values are nullable without defaults."""

from typing import Literal

from pydantic import BaseModel

FundingStage = Literal[
    "Pre-seed",
    "Seed",
    "Series A",
    "Series B",
    "Series C",
    "Series D",
    "Series E or later",
    "Private equity",
    "Public",
    "Bootstrapped",
    "Acquired",
]


class Funding(BaseModel):
    stage: FundingStage | None
    amount: str | None  # as written in the source, e.g. "$40m"
    date: str | None  # YYYY-MM-DD or YYYY-MM
    source_url: str
    quote: str


class Headcount(BaseModel):
    employees: int
    source_url: str
    quote: str


class Geography(BaseModel):
    place: str
    source_url: str
    quote: str


class Sector(BaseModel):
    label: str  # two to four words, e.g. "Energy software"
    source_url: str
    quote: str


class EnrichmentFacts(BaseModel):
    funding: Funding | None
    headcount: Headcount | None
    geographies: list[Geography]
    sector: Sector | None
