"""Read-only queries for the Activity page: the org's run queue and recent
failures. Its schedule comes from schedules.queries."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.projects.tables import projects
from app.features.runs.tables import runs

ACTIVE = ("queued", "running")
FAILURES_SINCE = timedelta(days=7)
FAILURES_LIMIT = 20


def runs_with_project() -> Select:
    return select(*runs.c, projects.c.name.label("project_name")).join(
        projects,
        (projects.c.id == runs.c.project_id) & (projects.c.org_id == runs.c.org_id),
    )


async def list_active_runs(conn: AsyncConnection, org_id: UUID) -> list[dict]:
    stmt = (
        runs_with_project()
        .where(runs.c.org_id == org_id, runs.c.status.in_(ACTIVE))
        # Running first: one schedule check queues its runs in one transaction,
        # so they share a created_at and would otherwise sort arbitrarily.
        .order_by((runs.c.status == "running").desc(), runs.c.created_at)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def list_recent_failures(conn: AsyncConnection, org_id: UUID) -> list[dict]:
    stmt = (
        runs_with_project()
        .where(
            runs.c.org_id == org_id,
            runs.c.status == "failed",
            runs.c.created_at > func.now() - FAILURES_SINCE,
        )
        .order_by(runs.c.created_at.desc())
        .limit(FAILURES_LIMIT)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def last_system_run_at(conn: AsyncConnection, org_id: UUID) -> datetime | None:
    # created_by is null only on runs the cron queued.
    stmt = select(func.max(runs.c.created_at)).where(
        runs.c.org_id == org_id, runs.c.created_by.is_(None)
    )
    return (await conn.execute(stmt)).scalar_one_or_none()
