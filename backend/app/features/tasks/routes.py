"""Follow-up tasks: the Tasks page, drafting a due follow-up, skipping, call
tasks, and marking an opportunity replied or unsubscribed.

Behind the people switch, like the rest of outreach; acting needs edit rights
on the opportunity's project. Audit rows carry context only. Mark as replied
and unsubscribed apply the stop rules at once; slice 34 will set the same
stamps from a classified reply.
"""

import logging
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn, open_conn
from app.features.contacts import queries as contact_queries
from app.features.contacts.access import require_people
from app.features.contacts.routes import context, load_editable_opportunity
from app.features.demo.server import require_run_server
from app.features.opportunities import queries as opportunity_queries
from app.features.projects.routes import load_editable
from app.features.runs import queries as run_queries
from app.features.runs.schemas import RunOut
from app.features.tasks import queries, stops
from app.features.tasks.schedule import uk_date
from app.features.tasks.schemas import CallTaskIn, TaskListItem, TaskOut, TaskStatus

logger = logging.getLogger(__name__)

router = APIRouter(tags=["tasks"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


def conflict(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, detail)


async def load_task(
    conn: AsyncConnection, user: CurrentUser, task_id: UUID
) -> tuple[dict, dict]:
    # (task, opportunity) the user may act on.
    require_people(user)
    task = await queries.get_task(conn, user.org_id, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    o = await opportunity_queries.get_opportunity(
        conn, user.org_id, task["opportunity_id"]
    )
    await load_editable(conn, user, o["project_id"])
    return task, o


async def record(
    conn: AsyncConnection,
    user: CurrentUser,
    o: dict,
    kind: str,
    data: dict,
    action: str,
) -> None:
    await opportunity_queries.add_event(
        conn, user.org_id, o["id"], kind, data, user.user_id
    )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "opportunity",
        o["id"],
        action,
        after=context(o) | data,
    )


async def task_out(conn: AsyncConnection, user: CurrentUser, task_id: UUID) -> TaskOut:
    return TaskOut(**await queries.get_task(conn, user.org_id, task_id))


@router.get("/tasks")
async def list_tasks(
    user: User,
    conn: Conn,
    status_filter: Annotated[TaskStatus, Query(alias="status")] = "open",
) -> list[TaskListItem]:
    # Any org member may see the list; acting needs edit rights.
    require_people(user)
    rows = await queries.list_tasks(conn, user.org_id, status_filter)
    return [TaskListItem(**r) for r in rows]


def not_open(task: dict) -> str:
    if task["status"] == "stopped":
        return f"These follow-ups were stopped: {task['stop_detail']}"
    return f"This task is already {task['status']}"


@router.post("/tasks/{task_id}/draft", status_code=status.HTTP_201_CREATED)
async def draft_follow_up(task_id: UUID, user: User, conn: Conn) -> RunOut:
    task, o = await load_task(conn, user, task_id)
    require_run_server(user)
    if task["kind"] != "email":
        raise conflict("Only an email follow-up can be drafted")
    if task["status"] != "open":
        raise conflict(not_open(task))
    if task["due_on"] > uk_date(datetime.now(UTC)):
        raise conflict(f"This follow-up is due on {task['due_on']:%d %b %Y}")
    if task["step"] and task["step"] > 1:
        earlier = await queries.opportunity_tasks(conn, user.org_id, o["id"])
        if any(
            t["step"] == task["step"] - 1 and t["status"] == "open" for t in earlier
        ):
            raise conflict("Send or skip the earlier follow-up first")
    if reason := await stops.check(conn, user.org_id, o):
        # Recorded in its own transaction, since this request is refused.
        async with open_conn() as own:
            await stops.apply_stops(own, user.org_id, o, user.user_id)
        raise conflict(f"These follow-ups were stopped: {reason[1]}")
    run = await run_queries.create_run(
        conn,
        user.org_id,
        o["project_id"],
        user.user_id,
        "follow_up_draft",
        {"task_id": str(task_id)},
    )
    if run is None:
        raise conflict("A follow-up is already being written in this project")
    return RunOut(**run)


@router.post("/tasks/{task_id}/skip")
async def skip(task_id: UUID, user: User, conn: Conn) -> TaskOut:
    task, o = await load_task(conn, user, task_id)
    if task["status"] != "open":
        raise conflict(not_open(task))
    now = datetime.now(UTC)
    await queries.update_task(
        conn,
        user.org_id,
        task_id,
        {"status": "skipped", "done_at": now, "done_by": user.user_id},
    )
    await queries.withdraw_email(conn, user.org_id, task_id)
    data = {"task_id": str(task_id), "kind": task["kind"], "step": task["step"]}
    await record(conn, user, o, "task_skipped", data, "skip_task")
    return await task_out(conn, user, task_id)


@router.post("/tasks/{task_id}/done")
async def mark_done(task_id: UUID, user: User, conn: Conn) -> TaskOut:
    # Calls only: an email follow-up is done when it is sent.
    task, o = await load_task(conn, user, task_id)
    if task["kind"] != "call":
        raise conflict("An email follow-up is done when it is sent")
    if task["status"] != "open":
        raise conflict(not_open(task))
    await queries.update_task(
        conn,
        user.org_id,
        task_id,
        {"status": "done", "done_at": datetime.now(UTC), "done_by": user.user_id},
    )
    await record(conn, user, o, "task_done", {"task_id": str(task_id)}, "done_task")
    return await task_out(conn, user, task_id)


@router.post(
    "/opportunities/{opportunity_id}/tasks", status_code=status.HTTP_201_CREATED
)
async def add_call(
    opportunity_id: UUID, body: CallTaskIn, user: User, conn: Conn
) -> TaskOut:
    o = await load_editable_opportunity(conn, user, opportunity_id)
    note = " ".join(body.note.split()) if body.note else None
    task_id = await queries.insert_call(
        conn, user.org_id, opportunity_id, body.due_on, note, user.user_id
    )
    data = {"task_id": str(task_id), "due_on": body.due_on.isoformat()}
    await record(conn, user, o, "call_task_added", data, "add_call_task")
    return await task_out(conn, user, task_id)


@router.post("/opportunities/{opportunity_id}/replied")
async def mark_replied(opportunity_id: UUID, user: User, conn: Conn) -> list[TaskOut]:
    o = await load_editable_opportunity(conn, user, opportunity_id)
    if o.get("replied_at") is None:
        now = datetime.now(UTC)
        await opportunity_queries.update_opportunity(
            conn,
            user.org_id,
            opportunity_id,
            {"replied_at": now, "replied_by": user.user_id},
        )
        await record(conn, user, o, "reply_marked", {}, "mark_replied")
        o = await opportunity_queries.get_opportunity(conn, user.org_id, opportunity_id)
    await stops.apply_stops(conn, user.org_id, o, user.user_id)
    rows = await queries.opportunity_tasks(conn, user.org_id, opportunity_id)
    return [TaskOut(**t) for t in rows]


@router.post("/opportunities/{opportunity_id}/unsubscribed")
async def mark_unsubscribed(
    opportunity_id: UUID, user: User, conn: Conn
) -> list[TaskOut]:
    # The contact asked not to be emailed again: it stops every opportunity
    # that reaches them, and no email to them can be approved.
    o = await load_editable_opportunity(conn, user, opportunity_id)
    contact = None
    if o.get("contact_id"):
        contact = await contact_queries.get_contact(conn, user.org_id, o["contact_id"])
    if contact is None:
        raise conflict("There is no contact to unsubscribe")
    if contact.get("unsubscribed_at") is None:
        await contact_queries.mark_unsubscribed(conn, user.org_id, contact["id"])
        data = {"contact_id": str(contact["id"]), "job_title": contact["job_title"]}
        await record(conn, user, o, "unsubscribed", data, "mark_unsubscribed")
    for other in await contact_queries.opportunities_with_contact(
        conn, user.org_id, contact["id"]
    ):
        row = await opportunity_queries.get_opportunity(conn, user.org_id, other["id"])
        if row is not None:
            await stops.apply_stops(conn, user.org_id, row, user.user_id)
    rows = await queries.opportunity_tasks(conn, user.org_id, opportunity_id)
    return [TaskOut(**t) for t in rows]
