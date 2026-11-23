from typing import Any
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.research.tables import company_research

# The company page shows the newest notes; older ones stay for history.
MAX_NOTES = 20


async def save_research(
    conn: AsyncConnection, org_id: UUID, values: dict[str, Any]
) -> dict:
    stmt = (
        insert(company_research)
        .values(org_id=org_id, **values)
        .returning(*company_research.c)
    )
    return dict((await conn.execute(stmt)).mappings().one())


async def list_company_research(
    conn: AsyncConnection, org_id: UUID, company_id: UUID
) -> list[dict]:
    stmt = (
        select(company_research)
        .where(
            company_research.c.org_id == org_id,
            company_research.c.company_id == company_id,
        )
        .order_by(company_research.c.created_at.desc())
        .limit(MAX_NOTES)
    )
    return [dict(r) for r in (await conn.execute(stmt)).mappings().all()]
