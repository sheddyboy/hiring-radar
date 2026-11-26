"""Signals queries: which companies to check, and storing and listing signals."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies.tables import companies, evidence, project_companies
from app.features.signals.tables import company_signals
from app.features.vacancies.tables import project_vacancies, vacancies

# Same as vacancies.queries.MONITORED; not imported, since vacancies reads signals.
MONITORED = ("monitoring", "priority")
SKIPPED_STATUSES = ("excluded", "archived")
RECENT_PER_COMPANY = 3
# Same as vacancies.queries.OPEN: roles that are, or may be, still live.
OPEN = ("verified_live", "possibly_live")


async def list_companies_to_check(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    company_ids: list[UUID] | None,
) -> list[dict]:
    # The project's monitored companies, or the named ones in any active status.
    # Least recently checked first, so a capped run reaches the rest next time.
    pc = project_companies
    stmt = (
        select(companies)
        .join(pc, pc.c.company_id == companies.c.id)
        .where(
            pc.c.org_id == org_id,
            companies.c.org_id == org_id,
            pc.c.project_id == project_id,
        )
        .order_by(companies.c.signals_checked_at.asc().nulls_first(), companies.c.name)
    )
    if company_ids is None:
        stmt = stmt.where(pc.c.status.in_(MONITORED))
    else:
        stmt = stmt.where(
            companies.c.id.in_(company_ids), pc.c.status.not_in(SKIPPED_STATUSES)
        )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def list_signals_since(
    conn: AsyncConnection, org_id: UUID, company_ids: list[UUID], since: datetime
) -> dict[UUID, list[dict]]:
    # Signals published since a date, newest first, grouped by company.
    if not company_ids:
        return {}
    stmt = (
        select(company_signals)
        .where(
            company_signals.c.org_id == org_id,
            company_signals.c.company_id.in_(company_ids),
            company_signals.c.published_at >= since,
        )
        .order_by(company_signals.c.published_at.desc(), company_signals.c.kind)
    )
    grouped: dict[UUID, list[dict]] = {}
    for row in (await conn.execute(stmt)).mappings():
        grouped.setdefault(row["company_id"], []).append(dict(row))
    return grouped


async def list_recent_signals(
    conn: AsyncConnection,
    org_id: UUID,
    company_ids: list[UUID],
    since: datetime,
    per_company: int,
) -> dict[UUID, list[dict]]:
    # At most per_company of each company's newest signals since a date.
    if not company_ids:
        return {}
    rank = (
        func.row_number()
        .over(
            partition_by=company_signals.c.company_id,
            order_by=(company_signals.c.published_at.desc(), company_signals.c.kind),
        )
        .label("rank")
    )
    ranked = (
        select(company_signals, rank)
        .where(
            company_signals.c.org_id == org_id,
            company_signals.c.company_id.in_(company_ids),
            company_signals.c.published_at >= since,
        )
        .subquery()
    )
    stmt = (
        select(*(ranked.c[c.name] for c in company_signals.c))
        .where(ranked.c.rank <= per_company)
        .order_by(ranked.c.company_id, ranked.c.rank)
    )
    grouped: dict[UUID, list[dict]] = {}
    for row in (await conn.execute(stmt)).mappings():
        grouped.setdefault(row["company_id"], []).append(dict(row))
    return grouped


async def recent_signals(
    conn: AsyncConnection, org_id: UUID, company_ids: list[UUID]
) -> dict[UUID, list[dict]]:
    # What a vacancy shows and scoring sees: each company's newest few signals
    # from the last signals_recent_days.
    since = datetime.now(UTC) - timedelta(days=get_settings().signals_recent_days)
    return await list_recent_signals(
        conn, org_id, list(set(company_ids)), since, RECENT_PER_COMPANY
    )


async def get_signal(
    conn: AsyncConnection, org_id: UUID, signal_id: UUID
) -> dict | None:
    stmt = select(company_signals).where(
        company_signals.c.org_id == org_id, company_signals.c.id == signal_id
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def list_company_signals(
    conn: AsyncConnection, org_id: UUID, company_id: UUID
) -> list[dict]:
    stmt = (
        select(company_signals)
        .where(
            company_signals.c.org_id == org_id,
            company_signals.c.company_id == company_id,
        )
        .order_by(company_signals.c.published_at.desc(), company_signals.c.kind)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def evidence_ids(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, urls: list[str]
) -> dict[str, UUID]:
    # The evidence row behind each article, new or stored by an earlier run.
    if not urls:
        return {}
    stmt = select(evidence.c.source_url, evidence.c.id).where(
        evidence.c.org_id == org_id,
        evidence.c.company_id == company_id,
        evidence.c.source_url.in_(urls),
    )
    return {row.source_url: row.id for row in await conn.execute(stmt)}


async def add_signals(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, items: list[dict[str, Any]]
) -> int:
    # Returns how many were new; a kind already stored for an article is skipped.
    if not items:
        return 0
    rows = [{**item, "org_id": org_id, "company_id": company_id} for item in items]
    stmt = (
        insert(company_signals)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["company_id", "kind", "source_url"])
        .returning(company_signals.c.id)
    )
    return len((await conn.execute(stmt)).all())


async def mark_checked(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, at: datetime
) -> None:
    await conn.execute(
        update(companies)
        .where(companies.c.org_id == org_id, companies.c.id == company_id)
        .values(signals_checked_at=at)
    )


async def list_project_signals(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    since: datetime,
    kind: str | None,
    without_roles: bool,
    min_score: int,
    limit: int,
) -> list[dict]:
    # Signals at the project's active companies, newest first, each with how
    # many relevant roles the company has open for this project: open, scored
    # at or above min_score, and not dismissed. Zero marks a pre-vacancy lead.
    pc, pv = project_companies, project_vacancies
    relevant_roles = (
        select(func.count())
        .select_from(pv)
        .join(vacancies, vacancies.c.id == pv.c.vacancy_id)
        .where(
            pv.c.org_id == org_id,
            vacancies.c.org_id == org_id,
            pv.c.project_id == project_id,
            vacancies.c.company_id == company_signals.c.company_id,
            vacancies.c.status.in_(OPEN),
            pv.c.relevance_score >= min_score,
            pv.c.review_status != "dismissed",
        )
        .scalar_subquery()
    )
    stmt = (
        select(
            company_signals,
            companies.c.name.label("company_name"),
            pc.c.status.label("company_status"),
            relevant_roles.label("relevant_roles"),
        )
        .join(companies, companies.c.id == company_signals.c.company_id)
        .join(
            pc,
            (pc.c.company_id == company_signals.c.company_id)
            & (pc.c.project_id == project_id),
        )
        .where(
            company_signals.c.org_id == org_id,
            companies.c.org_id == org_id,
            pc.c.org_id == org_id,
            pc.c.status.not_in(SKIPPED_STATUSES),
            company_signals.c.published_at >= since,
        )
        .order_by(
            company_signals.c.published_at.desc(),
            companies.c.name,
            company_signals.c.kind,
        )
        .limit(limit)
    )
    if kind is not None:
        stmt = stmt.where(company_signals.c.kind == kind)
    if without_roles:
        stmt = stmt.where(relevant_roles == literal_column("0"))
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]
