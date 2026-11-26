from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.features.candidates.checks import (
    MAX_ACHIEVEMENTS,
    MAX_HEADLINE,
    MAX_ITEM,
    MAX_SUMMARY,
    MAX_TAG,
    MAX_TAGS,
    MAX_TITLE,
    clean,
    has_contact_details,
)

Seniority = Literal["junior", "mid", "senior", "director", "vp", "executive"]
Availability = Literal["available", "open_to_offers", "not_looking"]
NO_CONTACT = "No email address, link or phone number: profiles are anonymised"


def checked_text(value: str) -> str:
    value = clean(value)
    if has_contact_details(value):
        raise ValueError(NO_CONTACT)
    return value


def checked_list(values: list[str], max_len: int) -> list[str]:
    # Trimmed, blank items dropped, repeats removed, each checked.
    out: list[str] = []
    for value in values:
        value = checked_text(value)
        if len(value) > max_len:
            raise ValueError(f"Each item is at most {max_len} characters")
        if value and value not in out:
            out.append(value)
    return out


class CandidateFields(BaseModel):
    # Every field optional, so the same rules serve create and update.
    headline: str | None = Field(None, min_length=3, max_length=MAX_HEADLINE)
    current_title: str | None = Field(None, min_length=2, max_length=MAX_TITLE)
    seniority: Seniority | None = None
    sectors: list[str] | None = Field(None, max_length=MAX_TAGS)
    locations: list[str] | None = Field(None, max_length=MAX_TAGS)
    summary: str | None = Field(None, max_length=MAX_SUMMARY)
    achievements: list[str] | None = Field(None, max_length=MAX_ACHIEVEMENTS)
    availability: Availability | None = None

    @field_validator("headline", "current_title", "summary")
    @classmethod
    def text(cls, value: str | None) -> str | None:
        return None if value is None else checked_text(value)

    @field_validator("sectors", "locations")
    @classmethod
    def tags(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else checked_list(value, MAX_TAG)

    @field_validator("achievements")
    @classmethod
    def items(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else checked_list(value, MAX_ITEM)


class CandidateCreate(CandidateFields):
    headline: str = Field(min_length=3, max_length=MAX_HEADLINE)
    current_title: str = Field(min_length=2, max_length=MAX_TITLE)
    seniority: Seniority
    sectors: list[str] = Field(default_factory=list, max_length=MAX_TAGS)
    locations: list[str] = Field(default_factory=list, max_length=MAX_TAGS)
    summary: str = Field("", max_length=MAX_SUMMARY)
    achievements: list[str] = Field(default_factory=list, max_length=MAX_ACHIEVEMENTS)
    availability: Availability = "open_to_offers"


class CandidateUpdate(CandidateFields):
    @model_validator(mode="after")
    def something(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Nothing to change")
        for name in ("headline", "current_title", "seniority", "availability"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be empty")
        return self


class CandidateOut(BaseModel):
    id: UUID
    headline: str
    current_title: str
    seniority: Seniority
    sectors: list[str]
    locations: list[str]
    summary: str
    achievements: list[str]
    availability: Availability
    status: Literal["active", "archived"]
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime


class CandidatePickOut(BaseModel):
    # The candidate an opportunity leads with, shown on its page.
    candidate_id: UUID
    headline: str
    current_title: str
    status: Literal["active", "archived"]
    score: int | None
    reasons: list[str]
    source: Literal["llm", "consultant"]


class CandidateChoice(BaseModel):
    candidate_id: UUID
