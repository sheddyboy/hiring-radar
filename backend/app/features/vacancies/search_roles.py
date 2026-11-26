"""Search roles in a company's refresh (slice 19): look for its roles on job
boards at most once per search_roles_recheck_hours, store them as search roles,
and close the ones search has not returned for search_role_close_days.

Search roles are never verified_live and no feed closes them. A failed search
or LLM reply changes nothing and leaves the company due for another search."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.vacancies import queries
from app.features.vacancies.matching import seniority
from app.features.vacancies.queries import SEARCH, TRACKED
from app.features.vacancies.sources.search import search_roles

# Run stats this adds, all present in refresh STATS.
STATS = (
    "searched",
    "search_roles",
    "search_roles_new",
    "search_roles_closed",
    "searches",
    "search_failures",
    "search_dropped",
    "agency_ads",
    "search_duplicates",
)


def search_event(previous: dict[str, Any] | None, job: dict[str, Any]) -> dict | None:
    # Like refresh's job_event, but a search sighting never verifies a role.
    if previous is None:
        return {"kind": "first_seen", "data": {"title": job["title"], "by": SEARCH}}
    changes = {
        field: {"old": previous[field], "new": job[field]}
        for field in TRACKED
        if previous[field] != job[field]
    }
    if previous["status"] == "closed":
        return {"kind": "reopened", "data": {"changes": changes}}
    if changes:
        return {"kind": "changed", "data": {"changes": changes}}
    return None


def due(company: dict[str, Any], now: datetime) -> bool:
    settings = get_settings()
    if not settings.search_roles_enabled:
        return False
    last = company.get("roles_searched_at")
    return last is None or last < now - timedelta(
        hours=settings.search_roles_recheck_hours
    )


async def search_company_roles(
    conn: AsyncConnection,
    org_id: UUID,
    company: dict[str, Any],
    now: datetime,
    budget: dict[str, Any] | None = None,
    target_roles: list[str] | None = None,
) -> dict[str, int]:
    if not due(company, now):
        return {}
    company_id = company["id"]
    anchors = [company["domain"]] + [
        a["alias_domain"]
        for a in await company_queries.list_aliases(conn, org_id, company_id)
    ]
    found = await search_roles(company, anchors, now, budget, target_roles)
    counts = {"searched": 1, **found["counts"]}
    if not found["complete"]:
        return counts
    existing = {
        row["source_job_id"]: row
        for row in await queries.list_company_vacancies(conn, org_id, company_id)
        if row["source"] == SEARCH
    }
    fetched = {
        job["source_job_id"]: {**job, "seniority": seniority(job["title"])}
        for job in found["jobs"]
    }
    ids = await queries.upsert_search_roles(
        conn, org_id, company_id, list(fetched.values())
    )
    events = []
    for key, job in fetched.items():
        event = search_event(existing.get(key), job)
        if event is not None:
            events.append({"vacancy_id": ids[(SEARCH, key)], **event})
    closed = await queries.close_unseen_search_roles(
        conn,
        org_id,
        company_id,
        now - timedelta(days=get_settings().search_role_close_days),
    )
    events += [{"vacancy_id": vacancy_id, "kind": "closed"} for vacancy_id in closed]
    await queries.add_vacancy_events(conn, org_id, events)
    await company_queries.set_roles_searched(conn, org_id, company_id)
    counts |= {
        "search_roles": len(fetched),
        "search_roles_new": sum(1 for key in fetched if key not in existing),
        "search_roles_closed": len(closed),
    }
    return counts
