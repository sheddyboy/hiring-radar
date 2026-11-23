"""Operator CLI for onboarding.

uv run python -m app.features.accounts.seed create-org "Demo Search Partners"
uv run python -m app.features.accounts.seed add-user --org-id ID --email E \
    --name "Full Name" --role admin

add-user needs the person to have signed in once, so Supabase has their auth user.
"""

import argparse
import asyncio
import logging
from uuid import UUID

from app.config import get_settings
from app.db import get_engine
from app.features.accounts.queries import (
    create_organisation,
    create_profile,
    find_auth_user_id,
)
from app.logging import setup_logging

logger = logging.getLogger(__name__)


async def run(args: argparse.Namespace) -> None:
    async with get_engine().begin() as conn:
        if args.command == "create-org":
            org_id = await create_organisation(conn, args.name)
            logger.info("Created organisation %s", org_id)
        else:
            user_id = await find_auth_user_id(conn, args.email)
            if user_id is None:
                raise SystemExit("No Supabase user with that email. Sign in first.")
            await create_profile(conn, user_id, args.org_id, args.name, args.role)
            logger.info("Created profile %s in org %s", user_id, args.org_id)
    await get_engine().dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="seed")
    sub = parser.add_subparsers(dest="command", required=True)
    org = sub.add_parser("create-org")
    org.add_argument("name")
    user = sub.add_parser("add-user")
    user.add_argument("--org-id", type=UUID, required=True)
    user.add_argument("--email", required=True)
    user.add_argument("--name", required=True)
    user.add_argument("--role", choices=["admin", "consultant"], default="consultant")
    setup_logging(get_settings())
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
