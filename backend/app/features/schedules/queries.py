from typing import Any
from uuid import UUID

from sqlalchemy import Text, cast, exists, func, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.accounts.queries import mode_org_ids
from app.features.companies.tables import companies, project_companies
from app.features.projects.tables import projects
from app.features.runs.tables import runs
from app.features.schedules.rules import DEFAULT, ORG_DEFAULTS
from app.features.schedules.tables import org_settings
from app.features.vacancies.queries import is_monitored

SETTINGS = tuple(ORG_DEFAULTS)


async def get_org_settings(conn: AsyncConnection, org_id: UUID) -> dict[str, Any]:
    # The org's saved settings, or the defaults with no updated_* when none.
    stmt = select(org_settings).where(org_settings.c.org_id == org_id)
    row = (await conn.execute(stmt)).mappings().first()
    if row is None:
        return {**ORG_DEFAULTS, "updated_by": None, "updated_at": None}
    return {key: row[key] for key in (*SETTINGS, "updated_by", "updated_at")}


async def upsert_org_settings(
    conn: AsyncConnection, org_id: UUID, user_id: UUID, values: dict[str, Any]
) -> None:
    changes = {**values, "updated_by": user_id, "updated_at": func.now()}
    stmt = (
        insert(org_settings)
        .values(org_id=org_id, **changes)
        .on_conflict_do_update(index_elements=["org_id"], set_=changes)
    )
    await conn.execute(stmt)


def org_value(column: str):
    # The org's setting, or its default when the org has saved none.
    return func.coalesce(org_settings.c[column], literal(ORG_DEFAULTS[column]))


def last_run_of(kind: str):
    # Latest run of the kind by anyone, of any status: what due counts from.
    return (
        select(func.max(runs.c.created_at))
        .where(
            runs.c.project_id == projects.c.id,
            runs.c.org_id == projects.c.org_id,
            runs.c.kind == kind,
        )
        .scalar_subquery()
    )


async def list_project_schedules(
    conn: AsyncConnection, org_id: UUID | None = None
) -> list[dict]:
    # Active projects with what schedules.rules.schedule_for needs. The
    # scheduler serves every org of its mode, so with no org_id it filters to
    # mode_org_ids(), like claim_next_run; the Activity page passes its own org.
    pc = project_companies
    monitors = exists().where(
        pc.c.project_id == projects.c.id,
        pc.c.org_id == projects.c.org_id,
        is_monitored(),
    )
    monitored_count = (
        select(func.count())
        .select_from(pc)
        .where(
            pc.c.project_id == projects.c.id,
            pc.c.org_id == projects.c.org_id,
            is_monitored(),
        )
        .scalar_subquery()
    )
    stmt = (
        select(
            projects.c.id,
            projects.c.org_id,
            projects.c.name,
            projects.c.target_volume,
            projects.c.search_frequency,
            projects.c.refresh_frequency,
            projects.c.run_time,
            org_value("discovery_frequency").label("org_discovery_frequency"),
            org_value("refresh_frequency").label("org_refresh_frequency"),
            org_value("run_time").label("org_run_time"),
            org_value("weekly_day").label("org_weekly_day"),
            monitors.label("monitors_companies"),
            monitored_count.label("monitored_count"),
            last_run_of("discovery").label("last_discovery_at"),
            last_run_of("refresh").label("last_refresh_at"),
            last_run_of("signals").label("last_signals_at"),
        )
        .outerjoin(org_settings, org_settings.c.org_id == projects.c.org_id)
        .where(projects.c.status == "active")
        .order_by(projects.c.name)
    )
    if org_id is not None:
        stmt = stmt.where(projects.c.org_id == org_id)
    else:
        stmt = stmt.where(projects.c.org_id.in_(mode_org_ids()))
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


def last_company_run():
    # Latest refresh run whose payload names the company, of any status.
    return (
        select(func.max(runs.c.created_at))
        .where(
            runs.c.org_id == companies.c.org_id,
            runs.c.kind == "refresh",
            runs.c.payload["company_ids"].contains(
                func.jsonb_build_array(cast(companies.c.id, Text))
            ),
        )
        .scalar_subquery()
    )


def host_project():
    # The project a company's own refresh runs under: its first active
    # monitoring project by name. A join, so only the company correlates.
    pc = project_companies
    return (
        select(projects.c.id)
        .join(
            pc, (pc.c.project_id == projects.c.id) & (pc.c.org_id == projects.c.org_id)
        )
        .where(
            pc.c.company_id == companies.c.id,
            pc.c.org_id == companies.c.org_id,
            projects.c.status == "active",
            is_monitored(),
        )
        .order_by(projects.c.name, projects.c.id)
        .limit(1)
        .correlate(companies)
        .scalar_subquery()
    )


def company_schedule_select():
    return select(
        companies.c.id,
        companies.c.org_id,
        companies.c.name,
        companies.c.refresh_frequency,
        companies.c.last_refreshed_at,
        org_value("run_time").label("org_run_time"),
        org_value("weekly_day").label("org_weekly_day"),
        last_company_run().label("last_company_run_at"),
        host_project().label("host_project_id"),
    ).outerjoin(org_settings, org_settings.c.org_id == companies.c.org_id)


async def list_company_schedules(
    conn: AsyncConnection, org_id: UUID | None = None
) -> list[dict]:
    # Companies on their own refresh schedule that an active project monitors,
    # with what rules.company_schedule_for needs and the host project. Like
    # list_project_schedules, the scheduler's orgs when there is no org_id.
    stmt = (
        company_schedule_select()
        .where(companies.c.refresh_frequency != DEFAULT)
        .where(host_project().is_not(None))
        .order_by(companies.c.name)
    )
    if org_id is not None:
        stmt = stmt.where(companies.c.org_id == org_id)
    else:
        stmt = stmt.where(companies.c.org_id.in_(mode_org_ids()))
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def get_company_schedule(
    conn: AsyncConnection, org_id: UUID, company_id: UUID
) -> dict | None:
    stmt = company_schedule_select().where(
        companies.c.org_id == org_id, companies.c.id == company_id
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None
