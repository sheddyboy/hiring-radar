from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.replies.effects import shifted_dues
from app.features.replies.tables import replies
from app.features.tasks.tables import tasks


async def insert_reply(
    conn: AsyncConnection,
    org_id: UUID,
    opportunity_id: UUID,
    contact_id: UUID | None,
    body: str,
    received_on: date,
    user_id: UUID,
) -> UUID:
    stmt = (
        insert(replies)
        .values(
            org_id=org_id,
            opportunity_id=opportunity_id,
            contact_id=contact_id,
            body=body,
            received_on=received_on,
            pasted_by=user_id,
        )
        .returning(replies.c.id)
    )
    return (await conn.execute(stmt)).scalar_one()


async def get_reply(conn: AsyncConnection, org_id: UUID, reply_id: UUID) -> dict | None:
    stmt = select(replies).where(replies.c.org_id == org_id, replies.c.id == reply_id)
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def opportunity_replies(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID
) -> list[dict]:
    stmt = (
        select(replies)
        .where(replies.c.org_id == org_id, replies.c.opportunity_id == opportunity_id)
        .order_by(replies.c.created_at.desc())
    )
    return [dict(r) for r in (await conn.execute(stmt)).mappings()]


async def update_reply(
    conn: AsyncConnection, org_id: UUID, reply_id: UUID, values: dict[str, Any]
) -> None:
    stmt = (
        update(replies)
        .where(replies.c.org_id == org_id, replies.c.id == reply_id)
        .values(**values, updated_at=func.now())
    )
    await conn.execute(stmt)


async def delete_reply(conn: AsyncConnection, org_id: UUID, reply_id: UUID) -> None:
    await conn.execute(
        delete(replies).where(replies.c.org_id == org_id, replies.c.id == reply_id)
    )


async def other_real_replies(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID, reply_id: UUID
) -> int:
    # Classified replies on the opportunity other than this one that are not
    # out of office: they keep the opportunity "replied".
    stmt = select(func.count()).where(
        replies.c.org_id == org_id,
        replies.c.opportunity_id == opportunity_id,
        replies.c.id != reply_id,
        replies.c["class"].isnot(None),
        replies.c["class"] != "out_of_office",
    )
    return int((await conn.execute(stmt)).scalar_one())


async def open_email_task_ids(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID
) -> list[UUID]:
    stmt = select(tasks.c.id).where(
        tasks.c.org_id == org_id,
        tasks.c.opportunity_id == opportunity_id,
        tasks.c.kind == "email",
        tasks.c.status == "open",
    )
    return [r[0] for r in (await conn.execute(stmt)).all()]


async def stopped_among(
    conn: AsyncConnection, org_id: UUID, task_ids: list[UUID]
) -> list[UUID]:
    if not task_ids:
        return []
    stmt = select(tasks.c.id).where(
        tasks.c.org_id == org_id, tasks.c.id.in_(task_ids), tasks.c.status == "stopped"
    )
    return [r[0] for r in (await conn.execute(stmt)).all()]


async def reopen_tasks(
    conn: AsyncConnection, org_id: UUID, task_ids: list[UUID]
) -> int:
    # Tasks this reply stopped, open again (an out-of-office reply, after all).
    if not task_ids:
        return 0
    stmt = (
        update(tasks)
        .where(
            tasks.c.org_id == org_id,
            tasks.c.id.in_(task_ids),
            tasks.c.status == "stopped",
        )
        .values(
            status="open",
            stop_reason=None,
            stop_detail=None,
            stopped_at=None,
            updated_at=func.now(),
        )
        .returning(tasks.c.id)
    )
    return len((await conn.execute(stmt)).all())


async def pause_tasks(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID, until: date
) -> int:
    # Open email follow-ups move past `until`, keeping their gaps
    # (effects.shifted_dues). Returns how many moved.
    stmt = (
        select(tasks.c.id, tasks.c.due_on)
        .where(
            tasks.c.org_id == org_id,
            tasks.c.opportunity_id == opportunity_id,
            tasks.c.kind == "email",
            tasks.c.status == "open",
        )
        .order_by(tasks.c.due_on, tasks.c.step)
    )
    rows = (await conn.execute(stmt)).all()
    moved = 0
    new_dues = shifted_dues([r[1] for r in rows], until)
    for (task_id, due), new in zip(rows, new_dues, strict=True):
        if new != due:
            await conn.execute(
                update(tasks)
                .where(tasks.c.org_id == org_id, tasks.c.id == task_id)
                .values(due_on=new, updated_at=func.now())
            )
            moved += 1
    return moved
