"""Shared helpers for job sources: one normalised job shape, short plain-text
extracts and timestamp cleanup."""

import html
import re
from datetime import UTC, datetime
from typing import Any

from app.features.companies.schemas import BOARD_RE, MAX_EXTRACT

SKIP_BLOCKS_RE = re.compile(r"<(script|style)\b.*?</\1>", re.I | re.S)
TAG_RE = re.compile(r"<[^>]+>")
# Removing inline tags leaves "word ," gaps; close them up.
SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:!?)])")
WORKPLACE_MODELS = {"onsite", "hybrid", "remote"}


def check_board(board: str) -> str:
    if not BOARD_RE.match(board):
        raise ValueError(f"Invalid ATS board: {board!r}")
    return board


def html_to_extract(value: str | None, limit: int = MAX_EXTRACT) -> str | None:
    # Greenhouse escapes its HTML, so unescape before and after removing tags.
    if not value:
        return None
    text = SKIP_BLOCKS_RE.sub(" ", html.unescape(value))
    text = " ".join(html.unescape(TAG_RE.sub(" ", text)).split())
    return SPACE_BEFORE_PUNCT_RE.sub(r"\1", text)[:limit] or None


def text_extract(value: str | None, limit: int = MAX_EXTRACT) -> str | None:
    if not value:
        return None
    return " ".join(value.split())[:limit] or None


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def from_epoch_ms(value: int | None) -> datetime | None:
    return datetime.fromtimestamp(value / 1000, tz=UTC) if value else None


def workplace_model(value: str | None) -> str | None:
    # "OnSite", "on-site", "Hybrid" and "remote" all map to one of three values.
    if not value:
        return None
    key = re.sub(r"[\s_-]", "", value).lower()
    return key if key in WORKPLACE_MODELS else None


def job(
    *,
    source: str,
    source_job_id: str,
    url: str,
    title: str,
    location: str | None = None,
    workplace_model: str | None = None,
    employment_type: str | None = None,
    posted_at: datetime | None = None,
    closes_at: datetime | None = None,
    description_extract: str | None = None,
) -> dict[str, Any]:
    # The one job shape every source returns, matching the vacancies columns.
    return {
        "source": source,
        "source_job_id": source_job_id,
        "url": url,
        "title": " ".join(title.split()),
        "location": location.strip() if location and location.strip() else None,
        "workplace_model": workplace_model,
        "employment_type": employment_type,
        "posted_at": as_utc(posted_at),
        # Only set when the source publishes a closing date (JSON-LD validThrough).
        "closes_at": as_utc(closes_at),
        "description_extract": description_extract,
    }
