from uuid import UUID

from sqlalchemy import Select, insert, select, text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.accounts.tables import organisations, profiles


def mode_org_ids() -> Select:
    # The orgs this process serves when it works across orgs (claiming runs,
    # the scheduler): demo orgs in DEMO_MODE=replay, real orgs otherwise. So a
    # replay worker never answers a real org's run from demo data, and a live
    # worker never sends a demo org's run to real sites.
    demo = get_settings().demo_mode == "replay"
    return select(organisations.c.id).where(organisations.c.is_demo.is_(demo))


async def get_profile(conn: AsyncConnection, user_id: UUID) -> dict | None:
    stmt = (
        select(
            profiles.c.id,
            profiles.c.org_id,
            profiles.c.full_name,
            profiles.c.role,
            organisations.c.name.label("org_name"),
            organisations.c.is_demo.label("org_is_demo"),
        )
        .join(organisations, organisations.c.id == profiles.c.org_id)
        .where(profiles.c.id == user_id)
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def create_organisation(conn: AsyncConnection, name: str) -> UUID:
    stmt = insert(organisations).values(name=name).returning(organisations.c.id)
    return (await conn.execute(stmt)).scalar_one()


async def create_profile(
    conn: AsyncConnection, user_id: UUID, org_id: UUID, full_name: str, role: str
) -> None:
    stmt = insert(profiles).values(
        id=user_id, org_id=org_id, full_name=full_name, role=role
    )
    await conn.execute(stmt)


async def find_auth_user_id(conn: AsyncConnection, email: str) -> UUID | None:
    # Supabase keeps signed-up users in auth.users. Used by the seed CLI only.
    stmt = text("SELECT id FROM auth.users WHERE lower(email) = lower(:email)")
    return (await conn.execute(stmt, {"email": email})).scalar_one_or_none()
