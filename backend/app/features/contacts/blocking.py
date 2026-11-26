"""Exclusion categories that forbid contacting anyone at a company.

Used by Find contact (refused) and by the opportunity page (a warning on the
contact card), and later by outreach. Client and live-assignment exclusions do
not block: they stop discovery, not conversations.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.exclusions import queries as exclusion_queries

BLOCKING = ("do_not_contact", "restricted")
BLOCKED_TEXT = {
    "do_not_contact": "This company is on the do-not-contact list",
    "restricted": "This company is restricted",
}


async def blocked_reason(
    conn: AsyncConnection, org_id: UUID, domain: str, name: str
) -> str | None:
    category = await exclusion_queries.blocking_exclusion(
        conn, org_id, domain, name, BLOCKING
    )
    return BLOCKED_TEXT.get(category) if category else None
