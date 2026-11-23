"""The parts of Exa Webset items we read, validated leniently.

Exa adds fields often, so unknown ones are ignored. The spec gives a
criterion's `satisfied` as true, false or "unclear", but real responses say
"yes" and "no"; both spellings map to yes, no or unclear.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Verdict = Literal["yes", "no", "unclear"]
YES = {"yes", "true"}
NO = {"no", "false"}


class Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class Reference(Lenient):
    url: str
    title: str | None = None
    snippet: str | None = None


class Evaluation(Lenient):
    criterion: str
    reasoning: str = ""
    satisfied: Verdict = "unclear"
    references: list[Reference] = []

    @field_validator("satisfied", mode="before")
    @classmethod
    def verdict(cls, value: Any) -> str:
        text = str(value).strip().lower()
        if text in YES:
            return "yes"
        if text in NO:
            return "no"
        return "unclear"

    @field_validator("references", mode="before")
    @classmethod
    def with_urls(cls, value: Any) -> list:
        return [r for r in value or [] if isinstance(r, dict) and r.get("url")]


class EnrichmentResult(Lenient):
    enrichment_id: str = Field(alias="enrichmentId")
    status: str = "completed"
    format: str | None = None
    result: list[str] | None = None
    reasoning: str | None = None
    references: list[Reference] = []

    @field_validator("references", mode="before")
    @classmethod
    def with_urls(cls, value: Any) -> list:
        return [r for r in value or [] if isinstance(r, dict) and r.get("url")]


class WebsetItem(Lenient):
    id: str
    source: str = "search"
    source_id: str | None = Field(default=None, alias="sourceId")
    properties: dict[str, Any] = {}
    evaluations: list[Evaluation] = []
    enrichments: list[EnrichmentResult] = []

    @field_validator("enrichments", mode="before")
    @classmethod
    def present(cls, value: Any) -> list:
        # Exa sends null while an item's enrichments are still running.
        return value or []
