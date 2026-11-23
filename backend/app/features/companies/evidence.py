"""Turns loose evidence dicts from discovery and enrichment into rows for the
evidence table."""

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from pydantic import ValidationError

from app.features.companies.schemas import EvidenceIn


def parse_date(value: Any) -> datetime | None:
    # Search dates arrive as loose strings: ISO ("2026-10-14") or, from older
    # news, RFC 2822 ("Mon, 03 Mar 2025 09:00:00 GMT"). Unreadable ones are dropped.
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def evidence_rows(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: dict[str, dict] = {}
    for item in items:
        try:
            row = EvidenceIn.model_validate(
                {**item, "published_at": parse_date(item.get("published_at"))}
            ).model_dump()
        except ValidationError:
            continue
        # One row per source_url: a repeat would clash inside a single insert.
        rows.setdefault(row["source_url"], row)
    return list(rows.values())
