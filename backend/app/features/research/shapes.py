"""The research note: the JSON schema Exa's agent fills, and its data shapes.

Every list item carries the URL it came from, so checks.py can drop items
from blocked sites. There are no fields for emails, phone numbers or personal
profiles, and no names: people appear only by role. A name the agent adds
anyway is dropped when the output is read into LeadershipChange.
"""

from typing import Any

from pydantic import BaseModel

NULLABLE_STRING = {"type": ["string", "null"]}
DATE = {
    "type": ["string", "null"],
    "description": "YYYY-MM-DD, or YYYY-MM when only the month is known",
}
URL = {
    "type": "string",
    "description": "The page this came from: the company's site, press or a filing",
}


def items(properties: dict[str, Any], description: str) -> dict[str, Any]:
    return {
        "type": "array",
        "description": description,
        "items": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


# Plain JSON Schema with no $ref, so any draft Exa accepts reads it.
OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "overview": {
            "type": "string",
            "description": "Two or three sentences: what the company does, for whom, "
            "and where it is based",
        },
        "ownership": {
            **NULLABLE_STRING,
            "description": "Independent, owned by another company, PE backed or "
            "listed, with the owner's name",
        },
        "funding": items(
            {
                "round": {"type": "string"},
                "date": DATE,
                "amount": NULLABLE_STRING,
                "url": URL,
            },
            "Equity funding rounds, newest first",
        ),
        "recent_developments": items(
            {"summary": {"type": "string"}, "date": DATE, "url": URL},
            "Expansion, acquisitions, launches, restructuring or results in the "
            "last 18 months, newest first",
        ),
        "leadership_changes": items(
            {
                "role": {"type": "string"},
                "change": {
                    "type": "string",
                    "description": "joined, left, promoted or announced",
                },
                "date": DATE,
                "url": URL,
            },
            "Senior hires and departures in the last 18 months",
        ),
        "hiring_signals": items(
            {"summary": {"type": "string"}, "date": DATE, "url": URL},
            "Signs the company is hiring senior people or growing teams",
        ),
        "bd_angle": {
            "type": "string",
            "description": "Why this company may need the senior hires named in the "
            "brief now, based only on the items above",
        },
        "open_questions": {
            "type": "array",
            "items": {"type": "string"},
            "description": "What the sources could not settle",
        },
    },
    "required": [
        "overview",
        "ownership",
        "funding",
        "recent_developments",
        "leadership_changes",
        "hiring_signals",
        "bd_angle",
        "open_questions",
    ],
    "additionalProperties": False,
}

# The list fields whose items carry a source URL.
SOURCED_LISTS = (
    "funding",
    "recent_developments",
    "leadership_changes",
    "hiring_signals",
)


class FundingRound(BaseModel):
    round: str
    date: str | None = None
    amount: str | None = None
    url: str


class Development(BaseModel):
    summary: str
    date: str | None = None
    url: str


class LeadershipChange(BaseModel):
    # Role only, never the person's name.
    role: str
    change: str
    date: str | None = None
    url: str


class ResearchNotes(BaseModel):
    overview: str
    ownership: str | None = None
    funding: list[FundingRound] = []
    recent_developments: list[Development] = []
    leadership_changes: list[LeadershipChange] = []
    hiring_signals: list[Development] = []
    bd_angle: str = ""
    open_questions: list[str] = []


class Source(BaseModel):
    url: str
    title: str | None = None
    # The note field Exa says this citation supports.
    field: str
