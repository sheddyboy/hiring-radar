"""Who may use people features (contacts).

Both must hold: PEOPLE_FEATURES_ENABLED is on, and the user's org is a demo
org. A real org never stores or sees a person, even if the setting is turned
on by mistake. Routes answer 404 when this is false, as if they did not exist.
"""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncConnection

from app.auth import CurrentUser
from app.config import get_settings
from app.features.accounts.tables import organisations


def people_allowed(user: CurrentUser) -> bool:
    return get_settings().people_features_enabled and user.org_is_demo


def require_people(user: CurrentUser) -> None:
    if not people_allowed(user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")


async def org_people_allowed(conn: AsyncConnection, org_id: UUID) -> bool:
    # The same rule for a run, which has no signed-in user: the setting is on
    # and the org is a demo org.
    if not get_settings().people_features_enabled:
        return False
    stmt = select(organisations.c.is_demo).where(organisations.c.id == org_id)
    return bool((await conn.execute(stmt)).scalar_one_or_none())
