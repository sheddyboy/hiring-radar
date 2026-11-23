"""Operator CLI for the fictional demo org.

uv run python -m app.features.demo.seed create
uv run python -m app.features.demo.seed load --org-id ID

create makes a new org flagged is_demo. Add a sign-in user to it with
`accounts.seed add-user --role admin`, then load. load replaces all of the
org's data with data.json, so it doubles as a reset. Both refuse any org
without is_demo, so real data is never touched.
"""

import argparse
import asyncio
import importlib
import logging
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncConnection

import app
from app.config import get_settings
from app.db import get_engine, metadata
from app.features.accounts.tables import organisations, profiles
from app.features.demo.build import TABLES, build_rows, load_data
from app.logging import setup_logging

logger = logging.getLogger(__name__)

DEMO_ORG_NAME = "Demo Search Partners"
# Kept on reset: the org itself and its sign-in users.
KEEP = {"organisations", "profiles"}


def register_all_tables() -> None:
    # Imports every tables.py, so metadata knows each table with an org_id
    # and a reset covers tables added later without editing this file.
    root = Path(app.__file__).parent
    importlib.import_module("app.audit")
    for path in sorted(root.rglob("tables.py")):
        parts = path.relative_to(root.parent).with_suffix("").parts
        importlib.import_module(".".join(parts))


async def create_demo_org(conn: AsyncConnection) -> UUID:
    stmt = (
        insert(organisations)
        .values(name=DEMO_ORG_NAME, is_demo=True)
        .returning(organisations.c.id)
    )
    return (await conn.execute(stmt)).scalar_one()


async def demo_owner(conn: AsyncConnection, org_id: UUID) -> UUID:
    # Refuses a non-demo org; returns the oldest admin, who owns the projects.
    is_demo = (
        await conn.execute(
            select(organisations.c.is_demo).where(organisations.c.id == org_id)
        )
    ).scalar_one_or_none()
    if not is_demo:
        raise SystemExit("Not a demo org: load only works on an org made by create.")
    owner = (
        await conn.execute(
            select(profiles.c.id)
            .where(profiles.c.org_id == org_id, profiles.c.role == "admin")
            .order_by(profiles.c.created_at)
            .limit(1)
        )
    ).scalar_one_or_none()
    if owner is None:
        raise SystemExit("No admin in the demo org: run accounts.seed add-user first.")
    return owner


async def wipe_org(conn: AsyncConnection, org_id: UUID) -> None:
    register_all_tables()
    for table in reversed(metadata.sorted_tables):
        if "org_id" in table.c and table.name not in KEEP:
            await conn.execute(delete(table).where(table.c.org_id == org_id))


async def load_demo(
    conn: AsyncConnection, org_id: UUID, now: datetime | None = None
) -> dict[str, int]:
    # Replaces the demo org's data; returns rows inserted per table.
    owner = await demo_owner(conn, org_id)
    await wipe_org(conn, org_id)
    rows = build_rows(load_data(), org_id, owner, now)
    for name in TABLES:
        if rows[name]:
            await conn.execute(insert(metadata.tables[name]), rows[name])
    return {name: len(rows[name]) for name in TABLES}


async def run(args: argparse.Namespace) -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        if args.command == "create":
            org_id = await create_demo_org(conn)
            logger.info("Created demo org %s", org_id)
        else:
            counts: dict[str, Any] = await load_demo(conn, args.org_id)
            logger.info("Loaded demo data: %s", counts)
    await engine.dispose()


def main() -> None:
    setup_logging(get_settings())
    parser = argparse.ArgumentParser(prog="demo.seed")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("create")
    load = sub.add_parser("load")
    load.add_argument("--org-id", type=UUID, required=True)
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
