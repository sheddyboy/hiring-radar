from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.accounts.tables import profiles
from app.features.projects.tables import project_members, projects


async def create_project(
    conn: AsyncConnection, org_id: UUID, owner_id: UUID, values: dict[str, Any]
) -> dict:
    # Inserts the project and its owner membership in the same transaction.
    stmt = (
        insert(projects)
        .values(org_id=org_id, owner_id=owner_id, **values)
        .returning(*projects.c)
    )
    project = dict((await conn.execute(stmt)).mappings().one())
    await add_member(conn, org_id, project["id"], owner_id, "owner")
    return project


async def list_projects(
    conn: AsyncConnection, org_id: UUID, status: str | None = None
) -> list[dict]:
    stmt = select(projects).where(projects.c.org_id == org_id)
    if status is not None:
        stmt = stmt.where(projects.c.status == status)
    stmt = stmt.order_by(projects.c.updated_at.desc())
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def get_project(
    conn: AsyncConnection, org_id: UUID, project_id: UUID
) -> dict | None:
    stmt = select(projects).where(
        projects.c.org_id == org_id, projects.c.id == project_id
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def update_project(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    values: dict[str, Any],
    criteria_changed: bool = False,
) -> dict | None:
    stamps = {"updated_at": func.now()}
    if criteria_changed:
        stamps["criteria_changed_at"] = func.now()
    stmt = (
        update(projects)
        .where(projects.c.org_id == org_id, projects.c.id == project_id)
        .values(**values, **stamps)
        .returning(*projects.c)
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def list_members(
    conn: AsyncConnection, org_id: UUID, project_id: UUID
) -> list[dict]:
    stmt = (
        select(
            project_members.c.profile_id,
            project_members.c.role,
            profiles.c.full_name,
        )
        .join(profiles, profiles.c.id == project_members.c.profile_id)
        .where(
            project_members.c.org_id == org_id,
            project_members.c.project_id == project_id,
        )
        .order_by(project_members.c.created_at)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def add_member(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    profile_id: UUID,
    role: str = "collaborator",
) -> None:
    stmt = insert(project_members).values(
        project_id=project_id, profile_id=profile_id, org_id=org_id, role=role
    )
    await conn.execute(stmt)


async def remove_member(
    conn: AsyncConnection, org_id: UUID, project_id: UUID, profile_id: UUID
) -> None:
    # Owner rows are never removed here; ownership transfer is a separate change.
    stmt = delete(project_members).where(
        project_members.c.org_id == org_id,
        project_members.c.project_id == project_id,
        project_members.c.profile_id == profile_id,
        project_members.c.role != "owner",
    )
    await conn.execute(stmt)
