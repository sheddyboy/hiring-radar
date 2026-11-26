"""Fact checks for an outreach draft. Pure functions.

A draft may state only what we hold. Run on the model's reply and again on
every consultant edit; a consultant's edit has no claims, so only the text
checks apply to it. Flags inform the consultant and never block saving; slice
32 refuses to submit a draft that still has any.

Known limit: numbers written as words ("seven months") are not checked.
"""

import re
from typing import Any

from app.features.candidates.checks import PHONE
from app.features.opportunities.checks import EMAIL

MAX_SUBJECT = 120
MAX_BODY = 1500
MAX_FLAG_TEXT = 120

# A number with an optional currency before it and a unit after it:
# £30m, $70m, 30%, 18 months, 201-500, 1,000.
NUMBER = re.compile(
    r"[£$€]?\d[\d,.]*(?:-\d[\d,.]*)?"
    r"(?:%|\s?(?:per cent|m|bn|k|x|million|billion|months?|years?|weeks?|days?)\b)?",
    re.IGNORECASE,
)
STAGE = re.compile(r"\bseries [a-h]\b", re.IGNORECASE)
# The whole link, so the flag shows what was written.
LINK = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)


def squash(text: str) -> str:
    # Lower case without spaces or thousands commas, so "£ 30m" meets "£30m".
    return re.sub(r"[\s,]", "", text.lower()).rstrip(".")


def flag(text: str, reason: str) -> dict[str, str]:
    return {"text": text.strip()[:MAX_FLAG_TEXT], "reason": reason}


def usable(subject: str, body: str) -> bool:
    subject, body = subject.strip(), body.strip()
    return (
        bool(subject)
        and bool(body)
        and len(subject) <= MAX_SUBJECT
        and len(body) <= MAX_BODY
    )


def claim_flags(claims: list[dict[str, Any]], ids: set[str]) -> list[dict[str, str]]:
    # Each claim must cite at least one fact, and only facts we gave.
    flags = []
    for claim in claims:
        cited = [str(f).strip().upper() for f in claim.get("facts") or []]
        if not cited:
            flags.append(flag(claim.get("text", ""), "uncited"))
        elif any(f not in ids for f in cited):
            flags.append(flag(claim.get("text", ""), "unknown_fact"))
    return flags


def text_flags(
    subject: str, body: str, facts: list[dict[str, str]]
) -> list[dict[str, str]]:
    # Numbers, amounts and stages must appear in some fact; no contact details.
    text = f"{subject}\n{body}"
    known = squash(" ".join(f["text"] for f in facts))
    flags = []
    contact_spans = []
    for pattern in (EMAIL, LINK, PHONE):
        for match in pattern.finditer(text):
            contact_spans.append(match.span())
            flags.append(flag(match.group(0), "contact_details"))
    for match in [*NUMBER.finditer(text), *STAGE.finditer(text)]:
        start, end = match.span()
        if any(a <= start < b for a, b in contact_spans):
            continue  # part of contact details, already flagged
        token = match.group(0).strip()
        if squash(token) not in known:
            flags.append(flag(token, "not_in_facts"))
    return flags


def all_flags(
    subject: str,
    body: str,
    facts: list[dict[str, str]],
    claims: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    ids = {f["id"] for f in facts}
    found = claim_flags(claims or [], ids) + text_flags(subject, body, facts)
    unique: list[dict[str, str]] = []
    for f in found:
        if f not in unique:
            unique.append(f)
    return unique
