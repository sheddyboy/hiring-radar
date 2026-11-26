"""Applying the stop rules (rules.py) to an opportunity's follow-ups.

`check(conn, org_id, opportunity_id)` reads the state and returns the reason
or None; `apply_stops` also stops every open task with that reason, withdraws
their unsent follow-up emails and writes one `follow_ups_stopped` event. It is
called on Mark as replied and unsubscribed, before a follow-up is drafted,
submitted, approved or resent, and by the worker's sweep (`sweep`).
"""

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import Select
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.contacts import queries as contact_queries
from app.features.contacts.blocking import BLOCKING
from app.features.exclusions import queries as exclusion_queries
from app.features.opportunities import queries as opportunity_queries
from app.features.tasks import queries
from app.features.tasks.rules import (
    COMPANY_REPLY_DAYS,
    TOUCH_WINDOW_DAYS,
    stop_reason,
)

logger = logging.getLogger(__name__)

CLIENT = ("client", "live_assignment")


async def gather_state(conn: AsyncConnection, org_id: UUID, o: dict) -> dict:
    now = datetime.now(UTC)
    contact = None
    if o.get("contact_id"):
        contact = await contact_queries.get_contact(conn, org_id, o["contact_id"])
    domain, name = o["company_domain"], o["company_name"]
    return {
        "company_name": name,
        "unsubscribed": bool(contact and contact.get("unsubscribed_at")),
        "replied": o.get("replied_at") is not None,
        "company_replied": await queries.company_replied(
            conn,
            org_id,
            o["company_id"],
            o["id"],
            now - timedelta(days=COMPANY_REPLY_DAYS),
        ),
        "blocking": await exclusion_queries.blocking_exclusion(
            conn, org_id, domain, name, BLOCKING
        ),
        "client": await exclusion_queries.blocking_exclusion(
            conn, org_id, domain, name, CLIENT
        ),
        "stage": o.get("stage"),
        "vacancy_status": o.get("vacancy_status"),
        "company_touches": await queries.company_touches(
            conn, org_id, o["company_id"], now - timedelta(days=TOUCH_WINDOW_DAYS)
        ),
    }


async def check(conn: AsyncConnection, org_id: UUID, o: dict) -> tuple[str, str] | None:
    return stop_reason(await gather_state(conn, org_id, o))


async def apply_stops(
    conn: AsyncConnection, org_id: UUID, o: dict, actor_id: UUID | None = None
) -> tuple[str, str] | None:
    # The reason the opportunity's follow-ups stop, after stopping them.
    reason = await check(conn, org_id, o)
    if reason is None:
        return None
    code, detail = reason
    stopped = await queries.stop_open_tasks(conn, org_id, o["id"], code, detail)
    if stopped:
        await opportunity_queries.add_event(
            conn,
            org_id,
            o["id"],
            "follow_ups_stopped",
            {"reason": code, "detail": detail, "tasks": stopped},
            actor_id,
        )
        logger.info("Stopped %s tasks on %s: %s", stopped, o["id"], code)
    return reason


async def sweep(conn: AsyncConnection, org_ids: list[UUID] | Select) -> int:
    # Every opportunity with open tasks in these orgs; returns how many stopped.
    stopped = 0
    for org_id, opportunity_id in await queries.opportunities_with_open_tasks(
        conn, org_ids
    ):
        o = await opportunity_queries.get_opportunity(conn, org_id, opportunity_id)
        if o is not None and await apply_stops(conn, org_id, o):
            stopped += 1
    return stopped
