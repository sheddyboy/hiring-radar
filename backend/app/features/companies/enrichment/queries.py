"""Enrichment queries: which companies to enrich, and filling their blanks."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.companies.tables import companies, project_companies

# A company is worth enriching while any of these is still blank.
HAS_BLANK = or_(
    companies.c.linkedin_url.is_(None),
    companies.c.size_band.is_(None),
    and_(companies.c.funding_note.is_(None), companies.c.funding_stage.is_(None)),
    companies.c.operating_geographies.is_(None),
    companies.c.companies_house_number.is_(None),
    companies.c.hq_location.is_(None),
    companies.c.sector.is_(None),
)
SKIPPED_STATUSES = ("excluded", "archived")


async def list_companies_to_enrich(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    company_ids: list[UUID] | None,
    retry_before: datetime,
    limit: int,
) -> list[dict]:
    # Named companies are enriched even if done recently; otherwise only those
    # with a blank field that were not tried since retry_before. Best fit first.
    # exa_item_id says discovery already has Exa's facts for it.
    pc = project_companies
    stmt = (
        select(companies, pc.c.exa_item_id)
        .join(pc, pc.c.company_id == companies.c.id)
        .where(
            pc.c.org_id == org_id,
            companies.c.org_id == org_id,
            pc.c.project_id == project_id,
            pc.c.status.not_in(SKIPPED_STATUSES),
        )
    )
    if company_ids is not None:
        stmt = stmt.where(companies.c.id.in_(company_ids))
    else:
        stmt = stmt.where(
            HAS_BLANK,
            or_(
                companies.c.enriched_at.is_(None),
                companies.c.enriched_at < retry_before,
            ),
        )
    stmt = stmt.order_by(pc.c.fit_score.desc().nulls_last(), companies.c.name).limit(
        limit
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def fill_company_fields(
    conn: AsyncConnection,
    org_id: UUID,
    company_id: UUID,
    values: dict[str, Any],
    sources: dict[str, str],
    stamp: bool,
    replace: dict[str, Any] | None = None,
) -> None:
    # values only fill blanks, so a consultant's value is never replaced.
    # replace sets columns outright: only the website-verified Companies House
    # number, which consultants cannot edit. Existing field_sources entries win
    # over new ones for the same field.
    sets: dict[str, Any] = {
        col: func.coalesce(companies.c[col], literal(value, companies.c[col].type))
        for col, value in values.items()
    }
    sets |= dict(replace or {})
    if sources:
        sets["field_sources"] = literal(sources, JSONB).op("||")(
            companies.c.field_sources
        )
    if values or replace:
        sets["updated_at"] = func.now()
    if stamp:
        sets["enriched_at"] = func.now()
    if not sets:
        return
    stmt = (
        update(companies)
        .where(companies.c.org_id == org_id, companies.c.id == company_id)
        .values(**sets)
    )
    await conn.execute(stmt)
