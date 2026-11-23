from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.projects.tables import projects
from app.features.schedules.rules import TZ
from app.features.schedules.tables import org_settings
from app.features.spend.tables import exa_calls

# Calls listed on the Activity spend card.
RECENT_CALLS = 10


def month_start(now: datetime) -> datetime:
    # Budgets run per calendar month in UK time, like the schedules.
    local = now.astimezone(TZ)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(
        UTC
    )


async def record_call(
    conn: AsyncConnection,
    org_id: UUID,
    *,
    kind: str,
    status: str,
    estimate_dollars: float,
    exa_id: str | None = None,
    project_id: UUID | None = None,
    run_id: UUID | None = None,
    units: dict[str, Any] | None = None,
    dashboard_url: str | None = None,
) -> dict[str, Any]:
    # Starts at the estimate; finish_call replaces it with Exa's figure.
    stmt = (
        insert(exa_calls)
        .values(
            org_id=org_id,
            project_id=project_id,
            run_id=run_id,
            kind=kind,
            exa_id=exa_id,
            status=status,
            cost_dollars=estimate_dollars,
            cost_source="estimate",
            units=units or {},
            dashboard_url=dashboard_url,
        )
        .returning(exa_calls)
    )
    return dict((await conn.execute(stmt)).mappings().one())


async def finish_call(
    conn: AsyncConnection,
    org_id: UUID,
    call_id: UUID,
    *,
    status: str,
    cost_dollars: float | None,
    units: dict[str, Any] | None = None,
) -> None:
    # cost_dollars None keeps the estimate (Exa reported nothing).
    values: dict[str, Any] = {"status": status, "finished_at": func.now()}
    if cost_dollars is not None:
        values.update(cost_dollars=cost_dollars, cost_source="exa")
    if units is not None:
        values["units"] = exa_calls.c.units.op("||")(units)
    stmt = (
        update(exa_calls)
        .where(exa_calls.c.org_id == org_id, exa_calls.c.id == call_id)
        .values(**values)
    )
    await conn.execute(stmt)


async def find_run_call(
    conn: AsyncConnection, org_id: UUID, run_id: UUID, kind: str
) -> dict[str, Any] | None:
    # The run's latest call of this kind, so a rerun can pick it up.
    stmt = (
        select(exa_calls)
        .where(
            exa_calls.c.org_id == org_id,
            exa_calls.c.run_id == run_id,
            exa_calls.c.kind == kind,
        )
        .order_by(exa_calls.c.created_at.desc())
        .limit(1)
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def month_spend(conn: AsyncConnection, org_id: UUID, now: datetime) -> float:
    stmt = select(func.coalesce(func.sum(exa_calls.c.cost_dollars), 0)).where(
        exa_calls.c.org_id == org_id, exa_calls.c.created_at >= month_start(now)
    )
    return float((await conn.execute(stmt)).scalar_one())


async def find_import(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    content_hash: str,
    since: datetime,
) -> dict[str, Any] | None:
    # A finished import of the same rows, so an unchanged list is not re-sent.
    stmt = (
        select(exa_calls)
        .where(
            exa_calls.c.org_id == org_id,
            exa_calls.c.project_id == project_id,
            exa_calls.c.kind == "import",
            exa_calls.c.status == "completed",
            exa_calls.c.units["hash"].astext == content_hash,
            exa_calls.c.created_at >= since,
        )
        .order_by(exa_calls.c.created_at.desc())
        .limit(1)
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def saved_monthly_cap(conn: AsyncConnection, org_id: UUID) -> float | None:
    # What an admin saved, or None when the org uses the settings default.
    stmt = select(org_settings.c.exa_monthly_budget_dollars).where(
        org_settings.c.org_id == org_id
    )
    value = (await conn.execute(stmt)).scalar_one_or_none()
    return None if value is None else float(value)


async def monthly_cap(conn: AsyncConnection, org_id: UUID) -> float:
    # The org's Exa cap for the month: every budget check reads this.
    saved = await saved_monthly_cap(conn, org_id)
    return get_settings().exa_monthly_budget_dollars if saved is None else saved


async def save_monthly_cap(
    conn: AsyncConnection, org_id: UUID, user_id: UUID, dollars: float | None
) -> None:
    # None goes back to the default. An org with no settings row gets one,
    # its schedule columns on their server defaults (the same as ORG_DEFAULTS).
    stmt = (
        pg_insert(org_settings)
        .values(org_id=org_id, exa_monthly_budget_dollars=dollars, updated_by=user_id)
        .on_conflict_do_update(
            index_elements=["org_id"], set_={"exa_monthly_budget_dollars": dollars}
        )
    )
    await conn.execute(stmt)


async def month_breakdown(
    conn: AsyncConnection, org_id: UUID, now: datetime
) -> list[dict[str, Any]]:
    # This month's spend grouped by kind, project and cost source, for the
    # Activity card to total however it shows them.
    stmt = (
        select(
            exa_calls.c.kind,
            exa_calls.c.project_id,
            projects.c.name.label("project_name"),
            exa_calls.c.cost_source,
            func.count().label("calls"),
            func.coalesce(func.sum(exa_calls.c.cost_dollars), 0).label("dollars"),
        )
        .select_from(
            exa_calls.outerjoin(
                projects,
                (projects.c.id == exa_calls.c.project_id)
                & (projects.c.org_id == exa_calls.c.org_id),
            )
        )
        .where(exa_calls.c.org_id == org_id, exa_calls.c.created_at >= month_start(now))
        .group_by(
            exa_calls.c.kind,
            exa_calls.c.project_id,
            projects.c.name,
            exa_calls.c.cost_source,
        )
    )
    rows = (await conn.execute(stmt)).mappings().all()
    return [{**row, "dollars": float(row["dollars"])} for row in rows]


async def recent_calls(
    conn: AsyncConnection, org_id: UUID, limit: int = RECENT_CALLS
) -> list[dict[str, Any]]:
    stmt = (
        select(
            exa_calls.c.id,
            exa_calls.c.kind,
            exa_calls.c.status,
            exa_calls.c.cost_dollars,
            exa_calls.c.cost_source,
            exa_calls.c.project_id,
            projects.c.name.label("project_name"),
            exa_calls.c.run_id,
            exa_calls.c.dashboard_url,
            exa_calls.c.created_at,
        )
        .select_from(
            exa_calls.outerjoin(
                projects,
                (projects.c.id == exa_calls.c.project_id)
                & (projects.c.org_id == exa_calls.c.org_id),
            )
        )
        .where(exa_calls.c.org_id == org_id)
        .order_by(exa_calls.c.created_at.desc())
        .limit(limit)
    )
    rows = (await conn.execute(stmt)).mappings().all()
    return [{**row, "cost_dollars": float(row["cost_dollars"])} for row in rows]
