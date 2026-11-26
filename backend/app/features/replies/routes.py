"""Replies: paste one onto an opportunity, classify it, change its class.

Behind the people switch (a reply is a person's own words); acting needs edit
rights on the opportunity's project. The reply text is returned to the page
only: audit rows and events carry the reply id and class.
"""

import logging
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.contacts.access import require_people
from app.features.contacts.routes import context, load_editable_opportunity
from app.features.demo.server import require_run_server
from app.features.opportunities import queries as opportunity_queries
from app.features.projects.routes import load_editable
from app.features.replies import queries
from app.features.replies.apply import apply_class
from app.features.replies.schemas import (
    ClassIn,
    ExampleReply,
    ReplyIn,
    ReplyOut,
    reply_out,
)
from app.features.runs import queries as run_queries

logger = logging.getLogger(__name__)

router = APIRouter(tags=["replies"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

# What to do next when a consultant sets the class themselves.
NEXT_STEPS = {
    "interested": "Send the candidate's profile and offer times for a call.",
    "meeting": "Confirm the time and prepare the candidate brief.",
    "referral": "Find the person they pointed to and contact them.",
    "not_now": "Add a call task to check in again in about three months.",
    "not_interested": "Close the opportunity and note the reason.",
    "out_of_office": "Follow-ups wait until they are back.",
    "unsubscribe": "Do not contact this person again.",
}


@router.get("/replies/examples")
async def examples(user: User) -> list[ExampleReply]:
    # Fictional replies the demo can paste in one click. People switch only,
    # which means a demo org.
    require_people(user)
    from app.features.demo.examples import example_replies

    return [ExampleReply(**e) for e in example_replies(date.today())]


async def load_reply(
    conn: AsyncConnection, user: CurrentUser, reply_id: UUID
) -> tuple[dict, dict]:
    require_people(user)
    reply = await queries.get_reply(conn, user.org_id, reply_id)
    if reply is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reply not found")
    o = await opportunity_queries.get_opportunity(
        conn, user.org_id, reply["opportunity_id"]
    )
    await load_editable(conn, user, o["project_id"])
    return reply, o


async def record(conn, user: CurrentUser, o: dict, kind: str, data: dict, action: str):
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


async def queue(
    conn: AsyncConnection, user: CurrentUser, o: dict, reply_id: UUID
) -> bool:
    run = await run_queries.create_run(
        conn,
        user.org_id,
        o["project_id"],
        user.user_id,
        "reply_classify",
        {"reply_id": str(reply_id)},
    )
    return run is not None


async def fresh(conn: AsyncConnection, user: CurrentUser, reply_id: UUID) -> ReplyOut:
    return reply_out(await queries.get_reply(conn, user.org_id, reply_id))


@router.post(
    "/opportunities/{opportunity_id}/replies", status_code=status.HTTP_201_CREATED
)
async def paste(
    opportunity_id: UUID, body: ReplyIn, user: User, conn: Conn
) -> ReplyOut:
    # Saves the reply and queues its classification. When another reply is
    # being classified in the project, it waits for "Classify".
    o = await load_editable_opportunity(conn, user, opportunity_id)
    require_run_server(user)
    reply_id = await queries.insert_reply(
        conn,
        user.org_id,
        opportunity_id,
        o.get("contact_id"),
        body.body.strip(),
        body.received_on or date.today(),
        user.user_id,
    )
    await record(
        conn, user, o, "reply_added", {"reply_id": str(reply_id)}, "paste_reply"
    )
    await queue(conn, user, o, reply_id)
    return await fresh(conn, user, reply_id)


@router.post("/replies/{reply_id}/classify", status_code=status.HTTP_202_ACCEPTED)
async def classify_again(reply_id: UUID, user: User, conn: Conn) -> ReplyOut:
    reply, o = await load_reply(conn, user, reply_id)
    require_run_server(user)
    if reply["class"] is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This reply is already classified"
        )
    if not await queue(conn, user, o, reply_id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Another reply is being read; try again in a moment",
        )
    return await fresh(conn, user, reply_id)


@router.put("/replies/{reply_id}/class")
async def set_class(reply_id: UUID, body: ClassIn, user: User, conn: Conn) -> ReplyOut:
    # The consultant's class replaces the model's and is applied at once.
    reply, o = await load_reply(conn, user, reply_id)
    cls = body.reply_class
    if cls == reply["class"]:
        return reply_out(reply)
    values = {
        "class": cls,
        "confidence": None,
        "reason": None,
        "next_step": NEXT_STEPS[cls],
        # Kept whatever the class, so changing back restores them; they are
        # only used for out of office and referral.
        "return_on": reply["return_on"],
        "referral_role": reply["referral_role"],
        "overridden_by": user.user_id,
    }
    # The change goes on the timeline before what it does.
    data = {"reply_id": str(reply_id), "before": reply["class"], "after": cls}
    await record(conn, user, o, "reply_overridden", data, "override_reply")
    await apply_class(conn, user.org_id, reply, values, "consultant", user.user_id)
    return await fresh(conn, user, reply_id)


@router.delete("/replies/{reply_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(reply_id: UUID, user: User, conn: Conn) -> Response:
    # Erases the text; what its class already did (stage, stops) stays.
    reply, o = await load_reply(conn, user, reply_id)
    await queries.delete_reply(conn, user.org_id, reply_id)
    await record(
        conn, user, o, "reply_deleted", {"reply_id": str(reply_id)}, "delete_reply"
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
