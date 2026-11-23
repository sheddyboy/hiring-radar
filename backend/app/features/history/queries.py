from uuid import UUID

from sqlalchemy import ColumnElement, Table, or_, select
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import audit_log
from app.features.accounts.tables import profiles
from app.features.vacancies.tables import vacancy_events


def mentions(key: str, value: UUID) -> ColumnElement[bool]:
    # Rows about one project or company: the entity itself, or a change whose
    # before or after names it (project companies, vacancies, runs).
    return or_(
        audit_log.c.entity_id == value,
        audit_log.c.after[key].astext == str(value),
        audit_log.c.before[key].astext == str(value),
    )


def with_actor(table: Table, org_id: UUID):
    return select(*table.c, profiles.c.full_name.label("actor_name")).outerjoin(
        profiles,
        (profiles.c.id == table.c.actor_id) & (profiles.c.org_id == org_id),
    )


async def list_audit(
    conn: AsyncConnection, org_id: UUID, key: str, value: UUID, limit: int
) -> list[dict]:
    # Newest first. key is "project_id" or "company_id".
    stmt = (
        with_actor(audit_log, org_id)
        .where(audit_log.c.org_id == org_id, mentions(key, value))
        .order_by(audit_log.c.created_at.desc())
        .limit(limit)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def list_vacancy_events(
    conn: AsyncConnection, org_id: UUID, vacancy_id: UUID
) -> list[dict]:
    # Oldest first, so it reads as the role's story.
    stmt = (
        with_actor(vacancy_events, org_id)
        .where(
            vacancy_events.c.org_id == org_id,
            vacancy_events.c.vacancy_id == vacancy_id,
        )
        .order_by(vacancy_events.c.created_at, vacancy_events.c.id)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]
