"""The 'refresh' run handler: fetch each monitored company's jobs from its ATS,
store them without duplicates, record what changed and close roles that left
the feed, then score the project's new and changed roles. A company with no
board known, detected or probed is read from its careers page JSON-LD instead.
A failed fetch never closes anything. The exception is a board refresh found
that now 404s: it is cleared and looked for again, and if nothing replaces it
its roles close.

A run whose payload names company_ids is a company's own scheduled refresh: it
refreshes only those and scores every active project monitoring them. A project
run skips companies on their own schedule that are already up to date by it."""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.companies import queries as company_queries
from app.features.companies.website import find_careers_url
from app.features.projects import queries as project_queries
from app.features.schedules import queries as schedule_queries
from app.features.schedules.rules import up_to_date
from app.features.spend import search_budget
from app.features.vacancies import dedupe, queries, scoring, search_roles
from app.features.vacancies.matching import seniority
from app.features.vacancies.queries import MANUAL, SEARCH, TRACKED
from app.features.vacancies.sources import SOURCES, careers_page
from app.features.vacancies.sources.detect import detect_boards
from app.features.vacancies.sources.probe import linked_board_ok, probe_ats
from app.streaming import emit_event
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)

# Sources raise these for a fetch that failed; ValueError covers bad bodies.
FETCH_ERRORS = (httpx.HTTPError, httpx.InvalidURL, ValueError)
# Statuses that mean a saved board no longer exists.
GONE_STATUSES = {404, 410}
# Run stats, all present even when zero.
STATS = (
    "companies",
    "fetched",
    "fetch_failures",
    "no_careers_url",
    "careers_found",
    "no_ats",
    "unsupported_source",
    "probed",
    "board_rejected",
    "board_gone",
    "careers_page",
    "up_to_date",
    "jobs_seen",
    "new",
    "changed",
    "reopened",
    "verified",
    "closed",
    "rule_filtered",
    "scored",
    "unscored",
    "llm_calls",
    "input_tokens",
    "output_tokens",
    *search_roles.STATS,
)
# Stats on how a board was looked for, not what became of the company.
HOW_FOUND = ("probed", "board_rejected", "board_gone", "careers_found")
# Event kind to the run stat it counts towards.
EVENT_STATS = {
    "first_seen": "new",
    "changed": "changed",
    "reopened": "reopened",
    "verified": "verified",
}

Job = dict[str, Any]
Key = tuple[str, str]


def job_key(row: dict[str, Any]) -> Key:
    return (row["source"], row["source_job_id"])


def job_event(previous: dict[str, Any] | None, job: Job) -> dict[str, Any] | None:
    # The event a fetched job earns, or None when nothing worth noting changed.
    # Unchanged live roles get none: last_verified_at already records the check.
    if previous is None:
        return {"kind": "first_seen", "data": {"title": job["title"]}}
    changes = {
        field: {"old": previous[field], "new": job[field]}
        for field in TRACKED
        if previous[field] != job[field]
    }
    if previous["status"] == "closed":
        return {"kind": "reopened", "data": {"changes": changes}}
    if previous["status"] != "verified_live":
        # Seen before only on a careers page or search; the ATS confirms it now.
        return {"kind": "verified", "data": {"changes": changes}}
    if changes:
        return {"kind": "changed", "data": {"changes": changes}}
    return None


async def sync_company(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, jobs: list[Job]
) -> dict[str, int]:
    existing = {
        job_key(row): row
        for row in await queries.list_company_vacancies(conn, org_id, company_id)
    }
    # A feed listing a job twice would make the upsert touch one row twice.
    fetched = {
        job_key(job): {**job, "seniority": seniority(job["title"])} for job in jobs
    }
    ids = await queries.upsert_vacancies(
        conn, org_id, company_id, list(fetched.values())
    )
    counts = {"jobs_seen": len(fetched)}
    events = []
    for key, job in fetched.items():
        event = job_event(existing.get(key), job)
        if event is not None:
            events.append({"vacancy_id": ids[key], **event})
            stat = EVENT_STATS[event["kind"]]
            counts[stat] = counts.get(stat, 0) + 1
    # One source per company for now, so any open role not in this feed is gone.
    # Manual roles come from no feed, so only a consultant closes them; search
    # roles close when search stops finding them (search_roles.py).
    closed = [
        row["id"]
        for key, row in existing.items()
        if key not in fetched
        and row["status"] != "closed"
        and row["source"] not in (MANUAL, SEARCH)
    ]
    await queries.close_vacancies(conn, org_id, closed)
    events += [{"vacancy_id": vacancy_id, "kind": "closed"} for vacancy_id in closed]
    counts["closed"] = len(closed)
    await queries.add_vacancy_events(conn, org_id, events)
    return counts


async def find_ats(
    company: dict[str, Any],
) -> tuple[tuple[str, str] | None, dict[str, int]]:
    # The first usable board the careers page links, else one found by probing.
    # Counts say how: "probed", and "board_rejected" for each linked board that
    # was dead or another company's.
    counts: dict[str, int] = {}
    linked: list[tuple[str, str]] = []
    if company["careers_url"]:
        try:
            linked = await detect_boards(company["careers_url"])
        except httpx.InvalidURL:
            pass
    for provider, board in linked:
        if await linked_board_ok(provider, board, company["domain"], company["name"]):
            return (provider, board), counts
        logger.info("Skipped linked %s board %s", provider, board)
        counts["board_rejected"] = counts.get("board_rejected", 0) + 1
    found = await probe_ats(company["domain"], company["name"])
    if found is not None:
        counts["probed"] = 1
    return found, counts


async def resolve_ats(
    conn: AsyncConnection, org_id: UUID, company: dict[str, Any]
) -> tuple[tuple[str, str] | None, dict[str, int]]:
    # (provider, board) or None, plus counts saying how a new board was found.
    if company["ats_provider"] and company["ats_board"]:
        return (company["ats_provider"], company["ats_board"]), {}
    found, counts = await find_ats(company)
    if found is not None:
        origin = "probed" if counts.get("probed") else "detected"
        await company_queries.set_company_ats(
            conn, org_id, company["id"], *found, origin
        )
    return found, counts


def board_gone(company: dict[str, Any], exc: Exception) -> bool:
    # A saved board refresh found that now 404s: the link went stale or the
    # company changed ATS. A consultant's board is theirs to fix, and other
    # errors (timeouts, 5xx) may pass.
    return (
        bool(company["ats_provider"])
        and company.get("ats_origin") != "consultant"
        and isinstance(exc, httpx.HTTPStatusError)
        and exc.response.status_code in GONE_STATUSES
    )


async def refresh_from_careers_page(
    conn: AsyncConnection, org_id: UUID, company: dict[str, Any]
) -> dict[str, int]:
    # No board anywhere: read JobPosting JSON-LD from the careers page. A page
    # that loads is synced like a feed, so postings that leave it close.
    try:
        jobs = await careers_page.fetch_jobs(company["careers_url"], company["domain"])
    except FETCH_ERRORS as exc:
        logger.warning(
            "Careers page failed for company %s: %s", company["id"], type(exc).__name__
        )
        return {"fetch_failures": 1}
    synced = await sync_company(conn, org_id, company["id"], jobs)
    return {"careers_page" if jobs else "no_ats": 1, **synced}


async def fill_careers_url(
    conn: AsyncConnection, org_id: UUID, company: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, int]]:
    # A company with no board and no careers URL: look for the careers page
    # its own site links, and save it so boards and JSON-LD can be read.
    if company["ats_provider"] or company["careers_url"]:
        return company, {}
    found = await find_careers_url(company["domain"])
    if found is None:
        return company, {}
    await company_queries.set_company_careers_url(conn, org_id, company["id"], found)
    return company | {"careers_url": found}, {"careers_found": 1}


async def refresh_feed(
    conn: AsyncConnection, org_id: UUID, company: dict[str, Any]
) -> dict[str, int]:
    # The company's own roles: its ATS board, else its careers page.
    company, found = await fill_careers_url(conn, org_id, company)
    ats, counts = await resolve_ats(conn, org_id, company)
    counts = {**found, **counts}
    if ats is None:
        if not company["careers_url"]:
            return {**counts, "no_careers_url": 1}
        return {**counts, **await refresh_from_careers_page(conn, org_id, company)}
    provider, board = ats
    fetch_jobs = SOURCES.get(provider)
    if fetch_jobs is None:
        return {**counts, "unsupported_source": 1}
    try:
        jobs = await fetch_jobs(board)
    except FETCH_ERRORS as exc:
        if board_gone(company, exc):
            # Forget it and look again now. The retry has no saved board, so
            # it can't come back here.
            logger.info("Board %s %s is gone, looking again", provider, board)
            await company_queries.clear_company_ats(conn, org_id, company["id"])
            blank = {"ats_provider": None, "ats_board": None, "ats_origin": None}
            retry = await refresh_feed(conn, org_id, company | blank)
            if "jobs_seen" not in retry:
                # Nothing replaced it, and unlike a timeout a 404 is a
                # definite answer: its roles are no longer live.
                retry |= await sync_company(conn, org_id, company["id"], [])
            return {**counts, "board_gone": 1, **retry}
        logger.warning(
            "Fetch failed for company %s on %s: %s",
            company["id"],
            provider,
            type(exc).__name__,
        )
        return {**counts, "fetch_failures": 1}
    synced = await sync_company(conn, org_id, company["id"], jobs)
    return {**counts, "fetched": 1, **synced}


async def refresh_company(
    conn: AsyncConnection,
    org_id: UUID,
    company: dict[str, Any],
    budget: dict[str, Any] | None = None,
    target_roles: list[str] | None = None,
) -> dict[str, int]:
    # Its feed first, then a search for roles elsewhere, whatever the feed did:
    # a company with no board or a failed fetch is searched too. budget is the
    # run's Exa search budget (spend.search_budget).
    counts = await refresh_feed(conn, org_id, company)
    found = await search_roles.search_company_roles(
        conn, org_id, company, datetime.now(UTC), budget, target_roles
    )
    counts = {**counts, **found}
    # Search roles the feed now lists, or that repeat each other, are hidden.
    # A feed role that closes frees its duplicates on the same pass.
    if found or counts.get("jobs_seen") is not None:
        counts |= await dedupe.dedupe_company(conn, org_id, company)
    return counts


async def traced_refresh_company(
    conn: AsyncConnection,
    org_id: UUID,
    company: dict[str, Any],
    budget: dict[str, Any] | None = None,
    target_roles: list[str] | None = None,
) -> dict[str, int]:
    # One span per company, so its ATS spans sit under the company they were
    # for and the trace shows the domain they were checked against.
    with chain_span(
        "refresh.company", f"{company['name']} ({company['domain']})"
    ) as span:
        span.set_attribute("company.id", str(company["id"]))
        span.set_attribute("company.domain", company["domain"])
        if company["careers_url"]:
            span.set_attribute("company.careers_url", company["careers_url"])
        if company["ats_provider"]:
            span.set_attribute(
                "company.ats", f"{company['ats_provider']}/{company['ats_board']}"
            )
        counts = await refresh_company(conn, org_id, company, budget, target_roles)
        set_json_output(span, {"summary": summary(counts), **counts})
    return counts


def summary(counts: dict[str, int]) -> str:
    text = feed_summary(counts)
    if counts.get("search_roles"):
        text += f", {counts['search_roles']} found by search"
    return text


def feed_summary(counts: dict[str, int]) -> str:
    if counts.get("up_to_date"):
        return "up to date on its own schedule"
    if "jobs_seen" not in counts:
        skipped = [
            key
            for key in counts
            if key not in HOW_FOUND and key not in search_roles.STATS
        ]
        return skipped[0].replace("_", " ")
    if counts.get("no_ats"):
        # The careers page loaded with no postings: no source was found, which
        # "0 roles" would hide. Roles it once listed can still close.
        closed = counts["closed"]
        return f"no ats, {closed} closed" if closed else "no ats"
    return (
        f"{counts['jobs_seen']} roles, {counts.get('new', 0)} new,"
        f" {counts['closed']} closed"
    )


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    org_id, run_id = run["org_id"], run["id"]
    project = await project_queries.get_project(conn, org_id, run["project_id"])
    if project is None:
        raise ValueError("Project not found")
    named = (run.get("payload") or {}).get("company_ids")
    company_ids = [UUID(str(value)) for value in named] if named else None
    monitored = await queries.list_monitored_companies(
        conn, org_id, project["id"], company_ids
    )
    stats = dict.fromkeys(STATS, 0) | {"companies": len(monitored)}
    if company_ids:
        names = ", ".join(company["name"] for company in monitored) or "nothing"
        message = f"Refreshing on its own schedule: {names}"
    else:
        message = f"Refreshing {len(monitored)} monitored companies"
    await emit_event(conn, org_id, run_id, "progress", message)
    org = await schedule_queries.get_org_settings(conn, org_id)
    now = datetime.now(UTC)
    budget = await search_budget.open_budget(conn, org_id)
    # The role search names what this project hires for (25 Nov review).
    target_roles = (project.get("criteria") or {}).get("target_roles") or []
    for company in monitored:
        if company_ids is None and up_to_date(
            company, org["run_time"], org["weekly_day"], now
        ):
            counts = {"up_to_date": 1}
        else:
            counts = await traced_refresh_company(
                conn, org_id, company, budget, target_roles
            )
            await company_queries.set_company_refreshed(conn, org_id, company["id"])
        for key, value in counts.items():
            stats[key] += value
        await emit_event(
            conn,
            org_id,
            run_id,
            "progress",
            f"{company['name']}: {summary(counts)}",
            counts,
        )
    await search_budget.record_searches(conn, run, budget)
    stats.update(search_budget.budget_stats(budget))
    if budget["skipped"]:
        await emit_event(
            conn,
            org_id,
            run_id,
            "progress",
            f"Exa budget reached: {budget['skipped']} role searches wait for the "
            "next refresh",
        )
    # Scores every unscored or changed role, including ones from earlier runs.
    # A company's own refresh scores each project monitoring it.
    scored = [project]
    if company_ids:
        scored = await queries.list_monitoring_projects(
            conn, org_id, [company["id"] for company in monitored]
        )
    for each in scored:
        for key, value in (await scoring.score_project(conn, run, each)).items():
            stats[key] += value
    logger.info(
        "Refresh fetched %s of %s companies: %s new, %s closed, %s scored",
        stats["fetched"],
        stats["companies"],
        stats["new"],
        stats["closed"],
        stats["scored"],
    )
    return stats
