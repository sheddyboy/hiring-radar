from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.companies.discovery.tables import discovery_previews


async def save_preview(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    created_by: UUID,
    criteria: dict[str, Any],
    plan: dict[str, Any],
) -> UUID:
    stmt = (
        insert(discovery_previews)
        .values(
            org_id=org_id,
            project_id=project_id,
            created_by=created_by,
            criteria=criteria,
            plan=plan,
        )
        .returning(discovery_previews.c.id)
    )
    return (await conn.execute(stmt)).scalar_one()


async def get_preview(
    conn: AsyncConnection, org_id: UUID, preview_id: UUID
) -> dict | None:
    stmt = select(discovery_previews).where(
        discovery_previews.c.org_id == org_id,
        discovery_previews.c.id == preview_id,
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def delete_expired(
    conn: AsyncConnection, org_id: UUID, project_id: UUID, before: datetime
) -> int:
    # A run ignores previews past their age (previewed.MAX_AGE), so these are
    # dead rows. Returns how many were deleted.
    stmt = delete(discovery_previews).where(
        discovery_previews.c.org_id == org_id,
        discovery_previews.c.project_id == project_id,
        discovery_previews.c.created_at < before,
    )
    return (await conn.execute(stmt)).rowcount
