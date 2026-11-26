from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.exclusions.tables import exclusions


async def create_exclusions(
    conn: AsyncConnection, org_id: UUID, created_by: UUID, items: list[dict[str, Any]]
) -> list[dict]:
    # Returns only the rows actually inserted; existing (kind, value) pairs are skipped.
    rows = [{**item, "org_id": org_id, "created_by": created_by} for item in items]
    stmt = (
        insert(exclusions)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["org_id", "kind", "value"])
        .returning(*exclusions.c)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def list_exclusions(
    conn: AsyncConnection,
    org_id: UUID,
    kind: str | None = None,
    category: str | None = None,
) -> list[dict]:
    stmt = select(exclusions).where(exclusions.c.org_id == org_id)
    if kind is not None:
        stmt = stmt.where(exclusions.c.kind == kind)
    if category is not None:
        stmt = stmt.where(exclusions.c.category == category)
    stmt = stmt.order_by(exclusions.c.created_at.desc())
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def delete_exclusion(
    conn: AsyncConnection, org_id: UUID, exclusion_id: UUID
) -> dict | None:
    stmt = (
        delete(exclusions)
        .where(exclusions.c.org_id == org_id, exclusions.c.id == exclusion_id)
        .returning(*exclusions.c)
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def is_excluded(
    conn: AsyncConnection, org_id: UUID, domain: str, name: str
) -> bool:
    # domain must be canonical; company names compare case-insensitively.
    stmt = select(exclusions.c.id).where(
        exclusions.c.org_id == org_id,
        or_(
            and_(exclusions.c.kind == "domain", exclusions.c.value == domain),
            and_(
                exclusions.c.kind == "company",
                func.lower(exclusions.c.value) == name.lower(),
            ),
        ),
    )
    return (await conn.execute(stmt.limit(1))).first() is not None


async def find_excluded(
    conn: AsyncConnection, org_id: UUID, domains: set[str], names: set[str]
) -> tuple[set[str], set[str]]:
    # Batch form of is_excluded. Returns the excluded domains and the excluded
    # company names (lower case) among those given.
    lowered = {name.lower() for name in names}
    if not domains and not lowered:
        return set(), set()
    stmt = select(exclusions.c.kind, exclusions.c.value).where(
        exclusions.c.org_id == org_id,
        or_(
            and_(exclusions.c.kind == "domain", exclusions.c.value.in_(domains)),
            and_(
                exclusions.c.kind == "company",
                func.lower(exclusions.c.value).in_(lowered),
            ),
        ),
    )
    found_domains: set[str] = set()
    found_names: set[str] = set()
    for kind, value in (await conn.execute(stmt)).all():
        if kind == "domain":
            found_domains.add(value)
        else:
            found_names.add(value.lower())
    return found_domains, found_names


async def blocking_exclusion(
    conn: AsyncConnection,
    org_id: UUID,
    domain: str,
    name: str,
    categories: tuple[str, ...],
) -> str | None:
    # The category of an exclusion in `categories` matching the company by
    # domain (canonical) or name, else None. Used to stop contact lookups and
    # outreach at do-not-contact and restricted companies.
    stmt = select(exclusions.c.category).where(
        exclusions.c.org_id == org_id,
        exclusions.c.category.in_(categories),
        or_(
            and_(exclusions.c.kind == "domain", exclusions.c.value == domain),
            and_(
                exclusions.c.kind == "company",
                func.lower(exclusions.c.value) == name.lower(),
            ),
        ),
    )
    return (await conn.execute(stmt.limit(1))).scalar_one_or_none()
