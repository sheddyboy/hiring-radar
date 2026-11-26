from typing import Any
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.candidates.tables import candidates, opportunity_candidates

MAX_LISTED = 500


async def list_candidates(
    conn: AsyncConnection, org_id: UUID, status: str = "active"
) -> list[dict]:
    stmt = (
        select(candidates)
        .where(candidates.c.org_id == org_id, candidates.c.status == status)
        .order_by(candidates.c.created_at.desc())
        .limit(MAX_LISTED)
    )
    return [dict(r) for r in (await conn.execute(stmt)).mappings()]


async def get_candidate(
    conn: AsyncConnection, org_id: UUID, candidate_id: UUID
) -> dict | None:
    stmt = select(candidates).where(
        candidates.c.org_id == org_id, candidates.c.id == candidate_id
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def create_candidate(
    conn: AsyncConnection, org_id: UUID, created_by: UUID, values: dict[str, Any]
) -> UUID:
    stmt = (
        insert(candidates)
        .values(org_id=org_id, created_by=created_by, **values)
        .returning(candidates.c.id)
    )
    return (await conn.execute(stmt)).scalar_one()


async def update_candidate(
    conn: AsyncConnection, org_id: UUID, candidate_id: UUID, values: dict[str, Any]
) -> None:
    stmt = (
        update(candidates)
        .where(candidates.c.org_id == org_id, candidates.c.id == candidate_id)
        .values(**values, updated_at=func.now())
    )
    await conn.execute(stmt)


async def get_pick(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID
) -> dict | None:
    # The opportunity's candidate with its headline and title.
    oc = opportunity_candidates
    stmt = (
        select(
            oc.c.candidate_id,
            oc.c.score,
            oc.c.reasons,
            oc.c.source,
            candidates.c.headline,
            candidates.c.current_title,
            candidates.c.status,
        )
        .join(
            candidates,
            (candidates.c.id == oc.c.candidate_id) & (candidates.c.org_id == org_id),
        )
        .where(oc.c.org_id == org_id, oc.c.opportunity_id == opportunity_id)
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def save_pick(
    conn: AsyncConnection,
    org_id: UUID,
    opportunity_id: UUID,
    values: dict[str, Any],
    over_consultant: bool,
) -> bool:
    # One pick per opportunity. The run passes over_consultant=False, so a
    # consultant's choice made meanwhile is never replaced; a consultant's
    # own choice passes True. Returns whether a row was written.
    oc = opportunity_candidates
    stmt = pg_insert(oc).values(org_id=org_id, opportunity_id=opportunity_id, **values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["opportunity_id"],
        set_={k: stmt.excluded[k] for k in values} | {"updated_at": func.now()},
        where=(oc.c.org_id == org_id)
        if over_consultant
        else (oc.c.org_id == org_id) & (oc.c.source != "consultant"),
    )
    return (await conn.execute(stmt)).rowcount == 1
