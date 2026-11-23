from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.accounts.tables import profiles
from app.features.templates.tables import targeting_templates as tt


def template_select():
    return select(*tt.c, profiles.c.full_name.label("created_by_name")).join(
        profiles, profiles.c.id == tt.c.created_by
    )


async def create_template(
    conn: AsyncConnection, org_id: UUID, created_by: UUID, values: dict[str, Any]
) -> UUID | None:
    # None when the org already has a template with this name.
    stmt = (
        insert(tt)
        .values(org_id=org_id, created_by=created_by, **values)
        .on_conflict_do_nothing(index_elements=["org_id", "name"])
        .returning(tt.c.id)
    )
    return (await conn.execute(stmt)).scalar_one_or_none()


async def list_templates(conn: AsyncConnection, org_id: UUID) -> list[dict]:
    stmt = template_select().where(tt.c.org_id == org_id).order_by(tt.c.name)
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def get_template(
    conn: AsyncConnection, org_id: UUID, template_id: UUID
) -> dict | None:
    stmt = template_select().where(tt.c.org_id == org_id, tt.c.id == template_id)
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def name_taken(
    conn: AsyncConnection, org_id: UUID, name: str, template_id: UUID
) -> bool:
    stmt = select(tt.c.id).where(
        tt.c.org_id == org_id, tt.c.name == name, tt.c.id != template_id
    )
    return (await conn.execute(stmt)).first() is not None


async def update_template(
    conn: AsyncConnection, org_id: UUID, template_id: UUID, values: dict[str, Any]
) -> None:
    stmt = (
        update(tt)
        .where(tt.c.org_id == org_id, tt.c.id == template_id)
        .values(**values, updated_at=func.now())
    )
    await conn.execute(stmt)


async def delete_template(
    conn: AsyncConnection, org_id: UUID, template_id: UUID
) -> None:
    stmt = delete(tt).where(tt.c.org_id == org_id, tt.c.id == template_id)
    await conn.execute(stmt)
