"""Scheduling: queue a discovery, vacancy refresh or news signals run for every
active project that is due by its schedule (schedules.rules: the project's own
frequency and time, else its org's), then a refresh for each company due on its
own schedule.
Due is counted from the runs table, so checking often never queues twice. The
worker calls queue_due every schedule_check_seconds and the Activity page can
call it for one org; this module's main() is a manual one-off check.

uv run python -m app.cron
"""

import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.db import get_engine, open_conn
from app.features.runs import queries as run_queries
from app.features.schedules import queries as schedule_queries
from app.features.schedules.rules import company_schedule_for, schedule_for
from app.logging import setup_logging

logger = logging.getLogger(__name__)

KINDS = ("discovery", "refresh", "signals")
Counts = dict[str, int]


async def due_project_runs(
    conn: AsyncConnection, org_id: UUID | None = None, now: datetime | None = None
) -> list[tuple[dict, str]]:
    # (project row, kind) for every project run that is due now.
    now = now or datetime.now(UTC)
    return [
        (project, kind)
        for project in await schedule_queries.list_project_schedules(conn, org_id)
        for kind in KINDS
        if schedule_for(project, kind, now)["state"] == "due"
    ]


async def due_company_hosts(
    conn: AsyncConnection, org_id: UUID | None = None, now: datetime | None = None
) -> dict[tuple[UUID, UUID], list[str]]:
    # Companies due on their own schedule, grouped by host project (their
    # first active monitoring project): {(org_id, project_id): company ids}.
    now = now or datetime.now(UTC)
    hosts: dict[tuple[UUID, UUID], list[str]] = {}
    for company in await schedule_queries.list_company_schedules(conn, org_id):
        if company_schedule_for(company, now)["state"] != "due":
            continue
        host = (company["org_id"], company["host_project_id"])
        hosts.setdefault(host, []).append(str(company["id"]))
    return hosts


async def queue_due_companies(
    conn: AsyncConnection, org_id: UUID | None = None, now: datetime | None = None
) -> Counts:
    # One refresh run per host project naming its due companies in
    # company_ids. A host whose refresh is already active is skipped: that run
    # reaches them anyway, since they are not up to date.
    counts = {"queued": 0, "skipped": 0}
    hosts = await due_company_hosts(conn, org_id, now)
    for (org, project_id), company_ids in hosts.items():
        run = await run_queries.create_run(
            conn, org, project_id, None, "refresh", {"company_ids": company_ids}
        )
        counts["queued" if run else "skipped"] += 1
    return counts


async def queue_due(
    conn: AsyncConnection, org_id: UUID | None = None, now: datetime | None = None
) -> dict[str, Counts]:
    # Every org when org_id is None. skipped: due, but a run of the kind is
    # already queued or running for the project.
    now = now or datetime.now(UTC)
    counts = {kind: {"queued": 0, "skipped": 0} for kind in KINDS}
    for project, kind in await due_project_runs(conn, org_id, now):
        # created_by None marks a system run. A scheduled discovery asks Exa
        # for at most exa_scheduled_count, appended to the project's webset.
        # None back means a run of this kind is already active.
        payload = {"scheduled": True} if kind == "discovery" else {}
        run = await run_queries.create_run(
            conn, project["org_id"], project["id"], None, kind, payload
        )
        counts[kind]["queued" if run else "skipped"] += 1
    counts["company_refresh"] = await queue_due_companies(conn, org_id, now)
    return counts


def describe(counts: dict[str, Counts]) -> str:
    return ", ".join(
        f"{c['queued']} {kind.replace('_', ' ')} queued ({c['skipped']} already active)"
        for kind, c in counts.items()
    )


async def main() -> None:
    setup_logging(get_settings())
    try:
        async with open_conn() as conn:
            counts = await queue_due(conn)
        logger.info("Schedule check: %s", describe(counts))
    finally:
        await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
