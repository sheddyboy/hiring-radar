"""What a sent email does to the follow-up sequence (slice 33).

A sent first email schedules the two follow-ups; a sent follow-up completes
its task, and the last one ends the sequence with no reply. Called by
outreach/approval.deliver after a successful send.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.opportunities import queries as opportunity_queries
from app.features.tasks import queries
from app.features.tasks.schedule import LAST_STEP, follow_up_dates


async def after_send(
    conn: AsyncConnection,
    org_id: UUID,
    msg: dict,
    opportunity_id: UUID,
    sent_at: datetime,
    actor_id: UUID | None,
) -> None:
    if msg["kind"] == "first_touch":
        # The first email moves an open opportunity to contacted (slice 34).
        o = await opportunity_queries.get_opportunity(conn, org_id, opportunity_id)
        if o is not None and o["stage"] == "open":
            await opportunity_queries.update_opportunity(
                conn, org_id, opportunity_id, {"stage": "contacted"}
            )
            await opportunity_queries.add_event(
                conn,
                org_id,
                opportunity_id,
                "stage_changed",
                {"before": "open", "after": "contacted"},
                None,
            )
        dates = follow_up_dates(sent_at)
        if await queries.insert_follow_ups(conn, org_id, opportunity_id, dates):
            data = {"due": [d.isoformat() for _, d in dates]}
            await opportunity_queries.add_event(
                conn, org_id, opportunity_id, "follow_ups_scheduled", data, None
            )
        return
    task = (
        await queries.get_task(conn, org_id, msg["task_id"])
        if msg.get("task_id")
        else None
    )
    if task is None:
        return
    await queries.update_task(
        conn,
        org_id,
        task["id"],
        {"status": "done", "done_at": sent_at, "done_by": actor_id},
    )
    if task["step"] == LAST_STEP:
        await opportunity_queries.add_event(
            conn, org_id, opportunity_id, "follow_ups_finished", {}, None
        )
