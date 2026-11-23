"""Our checks on an Agent run's output before it is saved as a note.

Exa's agent cites what it read, but its sources include sites we never use
(LinkedIn, funding databases, people-data brokers) and it can return links
that are not web pages. Items without a usable source are dropped, not kept
unsourced; the counts go to the run's stats.
"""

from typing import Any
from urllib.parse import urlsplit

from app.features.companies.discovery.gates import is_blocked
from app.features.research.shapes import SOURCED_LISTS, ResearchNotes, Source

MAX_SOURCES = 50


def is_web_url(url: str) -> bool:
    parts = urlsplit(url.strip())
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def usable(url: str) -> bool:
    return is_web_url(url) and not is_blocked(url)


def check_notes(notes: ResearchNotes) -> tuple[ResearchNotes, int]:
    # Returns the notes keeping only items with a usable URL, and how many
    # items were dropped.
    kept: dict[str, Any] = {}
    dropped = 0
    for field in SOURCED_LISTS:
        entries = getattr(notes, field)
        good = [e for e in entries if usable(e.url)]
        dropped += len(entries) - len(good)
        kept[field] = good
    return notes.model_copy(update=kept), dropped


def check_sources(grounding: list[dict[str, Any]]) -> tuple[list[Source], int]:
    # Flattens Exa's grounding into one source per URL, first field wins, and
    # returns the sources kept and how many citations were dropped.
    seen: set[str] = set()
    kept: list[Source] = []
    dropped = 0
    for ground in grounding:
        for citation in ground.get("citations") or []:
            url = citation.get("url") if isinstance(citation, dict) else None
            if not isinstance(url, str) or not usable(url):
                dropped += 1
                continue
            if url in seen:
                continue
            seen.add(url)
            kept.append(
                Source(
                    url=url,
                    title=citation.get("title"),
                    field=str(ground.get("field") or ""),
                )
            )
    return kept[:MAX_SOURCES], dropped
