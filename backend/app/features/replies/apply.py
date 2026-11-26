"""Applying a reply's class to its opportunity (slice 34).

The stage follows the class (effects.py). A real reply sets `replied_at`
and runs the follow-up stop rules (tasks/stops.py), remembering which tasks
it stopped; unsubscribe also marks the contact. Out of office pauses open
follow-ups instead. Changing a reply to out of office reopens what it
stopped. Events carry the class and counts, never the reply text.
"""

import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.contacts import queries as contact_queries
from app.features.opportunities import queries as opportunity_queries
from app.features.replies import queries
from app.features.replies.effects import is_reply, new_stage, resume_on
from app.features.tasks import stops

logger = logging.getLogger(__name__)


async def event(
    conn: AsyncConnection, org_id: UUID, o: dict, kind: str, data: dict, actor_id
) -> None:
    await opportunity_queries.add_event(conn, org_id, o["id"], kind, data, actor_id)


async def apply_class(
    conn: AsyncConnection,
    org_id: UUID,
    reply: dict,
    values: dict,
    source: str,
    actor_id: UUID | None,
) -> None:
    # Saves the class (`values` holds class, confidence, reason, next step,
    # return date, referral role) and applies what it means.
    o = await opportunity_queries.get_opportunity(conn, org_id, reply["opportunity_id"])
    if o is None:
        return
    cls, before = values["class"], reply.get("class")
    stage_before = reply.get("stage_before") or o["stage"]
    stopped_ids = [UUID(str(t)) for t in reply.get("stopped_task_ids") or []]

    if is_reply(before) and not is_reply(cls):
        # It was an out-of-office reply after all: undo what it stopped.
        resumed = await queries.reopen_tasks(conn, org_id, stopped_ids)
        stopped_ids = []
        others = await queries.other_real_replies(conn, org_id, o["id"], reply["id"])
        if not others:
            await opportunity_queries.update_opportunity(
                conn, org_id, o["id"], {"replied_at": None, "replied_by": None}
            )
            o = o | {"replied_at": None}
        if resumed:
            await event(
                conn, org_id, o, "follow_ups_resumed", {"tasks": resumed}, actor_id
            )

    target = new_stage(cls, stage_before)
    if target != o["stage"]:
        await opportunity_queries.update_opportunity(
            conn, org_id, o["id"], {"stage": target}
        )
        data = {"before": o["stage"], "after": target, "reply_class": cls}
        await event(conn, org_id, o, "stage_changed", data, actor_id)
        o = o | {"stage": target}

    if is_reply(cls):
        if cls == "unsubscribe" and o.get("contact_id"):
            contact = await contact_queries.get_contact(conn, org_id, o["contact_id"])
            if contact and not contact.get("unsubscribed_at"):
                await contact_queries.mark_unsubscribed(conn, org_id, contact["id"])
        if o.get("replied_at") is None:
            now = datetime.now(UTC)
            await opportunity_queries.update_opportunity(
                conn, org_id, o["id"], {"replied_at": now, "replied_by": actor_id}
            )
            o = o | {"replied_at": now}
        open_ids = await queries.open_email_task_ids(conn, org_id, o["id"])
        o = await opportunity_queries.get_opportunity(conn, org_id, o["id"])
        await stops.apply_stops(conn, org_id, o, actor_id)
        stopped_ids += await queries.stopped_among(conn, org_id, open_ids)
    else:
        until = resume_on(values.get("return_on"), reply["received_on"])
        paused = await queries.pause_tasks(conn, org_id, o["id"], until)
        if paused:
            data = {"until": until.isoformat(), "tasks": paused}
            await event(conn, org_id, o, "follow_ups_paused", data, actor_id)

    await queries.update_reply(
        conn,
        org_id,
        reply["id"],
        values
        | {
            "source": source,
            "stage_before": stage_before,
            "stopped_task_ids": [str(t) for t in dict.fromkeys(stopped_ids)],
            "classified_at": datetime.now(UTC),
        },
    )
    logger.info("Reply %s classified %s (%s)", reply["id"], cls, source)
