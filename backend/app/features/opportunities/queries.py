from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.companies.tables import companies
from app.features.history.queries import with_actor
from app.features.opportunities.tables import opportunities, opportunity_events
from app.features.signals.tables import company_signals
from app.features.vacancies.tables import vacancies

MAX_LISTED = 500


def opportunity_select(org_id: UUID) -> Select:
    # The opportunity with what it is about: its company, and the vacancy or
    # signal it came from. Every join is filtered by org as well as by key.
    o = opportunities
    return (
        select(
            *o.c,
            companies.c.name.label("company_name"),
            companies.c.domain.label("company_domain"),
            companies.c.sector.label("company_sector"),
            companies.c.size_band.label("company_size_band"),
            companies.c.funding_stage.label("company_funding_stage"),
            companies.c.funding_note.label("company_funding_note"),
            companies.c.funding_date.label("company_funding_date"),
            companies.c.summary.label("company_summary"),
            vacancies.c.title.label("vacancy_title"),
            vacancies.c.status.label("vacancy_status"),
            vacancies.c.url.label("vacancy_url"),
            vacancies.c.location.label("vacancy_location"),
            vacancies.c.seniority.label("vacancy_seniority"),
            vacancies.c.description_extract.label("vacancy_extract"),
            company_signals.c.kind.label("signal_kind"),
            company_signals.c.summary.label("signal_summary"),
            company_signals.c.published_at.label("signal_published_at"),
        )
        .join(
            companies,
            (companies.c.id == o.c.company_id) & (companies.c.org_id == org_id),
        )
        .outerjoin(
            vacancies,
            (vacancies.c.id == o.c.vacancy_id) & (vacancies.c.org_id == org_id),
        )
        .outerjoin(
            company_signals,
            (company_signals.c.id == o.c.signal_id)
            & (company_signals.c.org_id == org_id),
        )
        .where(o.c.org_id == org_id)
    )


async def list_project_opportunities(
    conn: AsyncConnection, org_id: UUID, project_id: UUID
) -> list[dict]:
    stmt = (
        opportunity_select(org_id)
        .where(opportunities.c.project_id == project_id)
        .order_by(opportunities.c.created_at.desc())
        .limit(MAX_LISTED)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def get_opportunity(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID
) -> dict | None:
    stmt = opportunity_select(org_id).where(opportunities.c.id == opportunity_id)
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def find_opportunity(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    vacancy_id: UUID | None,
    signal_id: UUID | None,
) -> dict | None:
    # The project's opportunity for this vacancy or this signal, if pursued.
    o = opportunities
    key = o.c.vacancy_id == vacancy_id if vacancy_id else o.c.signal_id == signal_id
    stmt = opportunity_select(org_id).where(o.c.project_id == project_id, key)
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def insert_opportunity(
    conn: AsyncConnection, org_id: UUID, values: dict[str, Any]
) -> UUID | None:
    # None when the project already pursues this vacancy or signal (the
    # partial unique indexes), so two clicks at once never make two rows.
    stmt = (
        pg_insert(opportunities)
        .values(org_id=org_id, **values)
        .on_conflict_do_nothing()
        .returning(opportunities.c.id)
    )
    return (await conn.execute(stmt)).scalar_one_or_none()


async def list_pending(
    conn: AsyncConnection, org_id: UUID, project_id: UUID, limit: int
) -> list[dict]:
    # Open opportunities with no hiring manager yet, oldest first. A
    # consultant's role (source set) is never guessed over.
    o = opportunities
    stmt = (
        opportunity_select(org_id)
        .where(
            o.c.project_id == project_id,
            o.c.stage == "open",
            o.c.hiring_manager_role.is_(None),
            o.c.hiring_manager_source.is_(None),
        )
        .order_by(o.c.created_at, o.c.id)
        .limit(limit)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def set_guess(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID, values: dict[str, Any]
) -> bool:
    # Saves the LLM's guess only while the role is still blank, so a correction
    # made while the run was thinking is never overwritten.
    o = opportunities
    stmt = (
        update(o)
        .where(
            o.c.org_id == org_id,
            o.c.id == opportunity_id,
            o.c.hiring_manager_role.is_(None),
            o.c.hiring_manager_source.is_(None),
        )
        .values(**values, hiring_manager_source="llm", updated_at=func.now())
    )
    return (await conn.execute(stmt)).rowcount == 1


async def update_opportunity(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID, values: dict[str, Any]
) -> None:
    stmt = (
        update(opportunities)
        .where(opportunities.c.org_id == org_id, opportunities.c.id == opportunity_id)
        .values(**values, updated_at=func.now())
    )
    await conn.execute(stmt)


async def add_event(
    conn: AsyncConnection,
    org_id: UUID,
    opportunity_id: UUID,
    kind: str,
    data: dict[str, Any],
    actor_id: UUID | None,
) -> None:
    stmt = insert(opportunity_events).values(
        org_id=org_id,
        opportunity_id=opportunity_id,
        kind=kind,
        data=data,
        actor_id=actor_id,
    )
    await conn.execute(stmt)


async def list_events(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID
) -> list[dict]:
    # Oldest first, like a vacancy timeline, with the actor's name (null = system).
    e = opportunity_events
    stmt = (
        with_actor(e, org_id)
        .where(e.c.org_id == org_id, e.c.opportunity_id == opportunity_id)
        .order_by(e.c.created_at, e.c.id)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]
