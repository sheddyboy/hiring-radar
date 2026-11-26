from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.contacts.tables import contacts
from app.features.opportunities.tables import opportunities

CONTACT_FIELDS = ("id", "company_id", "full_name", "job_title", "email", "source")


async def upsert_contacts(
    conn: AsyncConnection,
    org_id: UUID,
    company_id: UUID,
    people: list[dict[str, Any]],
    source: str,
    created_by: UUID,
) -> list[dict]:
    # One row per email at the company; a repeat lookup refreshes the name and
    # title. Returned in the order the provider gave them.
    if not people:
        return []
    rows = [
        {"org_id": org_id, "company_id": company_id, "source": source}
        | {"created_by": created_by}
        | {k: p[k] for k in ("full_name", "job_title", "email", "provider_ref")}
        for p in people
    ]
    stmt = insert(contacts).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["company_id", "email"],
        set_={
            "full_name": stmt.excluded.full_name,
            "job_title": stmt.excluded.job_title,
            "provider_ref": stmt.excluded.provider_ref,
        },
        where=contacts.c.org_id == org_id,
    ).returning(*contacts.c)
    by_email = {r["email"]: dict(r) for r in (await conn.execute(stmt)).mappings()}
    return [by_email[p["email"]] for p in people if p["email"] in by_email]


async def list_company_contacts(
    conn: AsyncConnection, org_id: UUID, company_id: UUID
) -> list[dict]:
    stmt = (
        select(contacts)
        .where(contacts.c.org_id == org_id, contacts.c.company_id == company_id)
        .order_by(contacts.c.created_at, contacts.c.job_title)
    )
    return [dict(r) for r in (await conn.execute(stmt)).mappings()]


async def get_contact(
    conn: AsyncConnection, org_id: UUID, contact_id: UUID
) -> dict | None:
    stmt = select(contacts).where(
        contacts.c.org_id == org_id, contacts.c.id == contact_id
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def opportunities_with_contact(
    conn: AsyncConnection, org_id: UUID, contact_id: UUID
) -> list[dict]:
    # The opportunities a removal unlinks, so each timeline can say so.
    stmt = select(opportunities.c.id, opportunities.c.project_id).where(
        opportunities.c.org_id == org_id, opportunities.c.contact_id == contact_id
    )
    return [dict(r) for r in (await conn.execute(stmt)).mappings()]


async def mark_unsubscribed(
    conn: AsyncConnection, org_id: UUID, contact_id: UUID
) -> None:
    stmt = (
        update(contacts)
        .where(contacts.c.org_id == org_id, contacts.c.id == contact_id)
        .values(unsubscribed_at=func.now())
    )
    await conn.execute(stmt)


async def delete_contact(conn: AsyncConnection, org_id: UUID, contact_id: UUID) -> bool:
    stmt = delete(contacts).where(
        contacts.c.org_id == org_id, contacts.c.id == contact_id
    )
    return (await conn.execute(stmt)).rowcount == 1
