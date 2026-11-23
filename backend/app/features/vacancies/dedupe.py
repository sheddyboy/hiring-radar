"""Search roles that repeat a role we already have (slice 19). Rules only.

A search role is a duplicate of a live feed role at the same company with the
same normalised title (or one a typo away) and a compatible location, or
failing that, of an earlier open search role that matches the same way (the
same advert on several boards). Nothing is deleted: duplicate_of is set, or
cleared when its target has gone, with a 'changed' event either way. Lists
hide duplicates."""

import re
from difflib import SequenceMatcher
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.vacancies import queries
from app.features.vacancies.queries import SEARCH

BRACKETS_RE = re.compile(r"\([^)]*\)|\[[^\]]*\]")
NON_WORD_RE = re.compile(r"[^a-z0-9]+")
# Titles this alike are one role: job boards copy titles with typos
# ("Commerical Lead"), while different roles differ by far more.
TITLE_SIMILARITY = 0.92
# Location words too common to show two places are the same.
LOCATION_NOISE = {"or", "and", "the", "uk", "remote", "hybrid", "united", "kingdom"}


def norm_title(title: str, company_name: str) -> str:
    # "Data Director, EU (m/f/d) @ Monzo" and "Data Director - EU" match.
    text = BRACKETS_RE.sub(" ", title.lower()).replace(company_name.lower(), " ")
    return " ".join(NON_WORD_RE.sub(" ", text).split())


def place_words(location: str | None) -> set[str]:
    words = set(NON_WORD_RE.sub(" ", (location or "").lower()).split())
    return {w for w in words if len(w) > 2 and w not in LOCATION_NOISE}


def same_place(a: str | None, b: str | None) -> bool:
    # Missing on either side, or naming a place in common.
    left, right = place_words(a), place_words(b)
    return not left or not right or bool(left & right)


def same_title(a: str, b: str) -> bool:
    return a == b or SequenceMatcher(None, a, b).ratio() >= TITLE_SIMILARITY


def matches(role: dict[str, Any], other: dict[str, Any], company_name: str) -> bool:
    return same_title(
        norm_title(role["title"], company_name),
        norm_title(other["title"], company_name),
    ) and same_place(role["location"], other["location"])


def duplicate_targets(
    rows: list[dict[str, Any]], company_name: str
) -> dict[UUID, UUID | None]:
    # What each open search role should be a duplicate of, or None.
    searched = sorted(
        (r for r in rows if r["source"] == SEARCH and r["status"] != "closed"),
        key=lambda r: (r["first_seen_at"], str(r["id"])),
    )
    if not searched:
        return {}
    live = [r for r in rows if r["status"] == "verified_live"]
    targets: dict[UUID, UUID | None] = {}
    originals: list[dict[str, Any]] = []
    for role in searched:
        target = next((r["id"] for r in live if matches(role, r, company_name)), None)
        if target is None:
            target = next(
                (r["id"] for r in originals if matches(role, r, company_name)), None
            )
        if target is None:
            originals.append(role)
        targets[role["id"]] = target
    return targets


async def dedupe_company(
    conn: AsyncConnection, org_id: UUID, company: dict[str, Any]
) -> dict[str, int]:
    rows = await queries.list_company_vacancies(conn, org_id, company["id"])
    targets = duplicate_targets(rows, company["name"])
    if not targets:
        return {}
    current = {r["id"]: r.get("duplicate_of") for r in rows}
    titles = {r["id"]: r.get("title") for r in rows}
    events = []
    for vacancy_id, target in targets.items():
        old = current[vacancy_id]
        if old == target:
            continue
        await queries.set_duplicate_of(conn, org_id, vacancy_id, target)
        # Titles read in the timeline; the id says which role it points at.
        events.append(
            {
                "vacancy_id": vacancy_id,
                "kind": "changed",
                "data": {
                    "changes": {
                        "duplicate_of": {
                            "old": titles.get(old) if old else None,
                            "new": titles[target] if target else None,
                        }
                    },
                    "duplicate_of_id": target,
                },
            }
        )
    await queries.add_vacancy_events(conn, org_id, events)
    return {"search_duplicates": sum(1 for t in targets.values() if t is not None)}
