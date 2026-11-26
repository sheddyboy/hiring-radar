"""Outreach drafts: start one, and let a consultant edit it.

Behind the people switch; edit rights on the opportunity's project. Subject
and body are returned to the page but never written to logs or audit rows.
"""

import logging
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.candidates import queries as candidate_queries
from app.features.contacts.access import require_people
from app.features.contacts.blocking import blocked_reason
from app.features.contacts.routes import context, load_editable_opportunity
from app.features.demo.server import require_run_server
from app.features.opportunities import queries as opportunity_queries
from app.features.outreach import checks, queries
from app.features.outreach.draft import NO_CANDIDATE
from app.features.outreach.schemas import DraftOut, DraftUpdate
from app.features.projects.routes import load_editable
from app.features.runs import queries as run_queries
from app.features.runs.schemas import RunOut

logger = logging.getLogger(__name__)

router = APIRouter(tags=["outreach"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


@router.post(
    "/opportunities/{opportunity_id}/draft", status_code=status.HTTP_201_CREATED
)
async def start_draft(opportunity_id: UUID, user: User, conn: Conn) -> RunOut:
    row = await load_editable_opportunity(conn, user, opportunity_id)
    require_run_server(user)
    reason = await blocked_reason(
        conn, user.org_id, row["company_domain"], row["company_name"]
    )
    if reason:
        raise HTTPException(status.HTTP_409_CONFLICT, reason)
    if await candidate_queries.get_pick(conn, user.org_id, opportunity_id) is None:
        raise HTTPException(status.HTTP_409_CONFLICT, NO_CANDIDATE)
    current = await queries.get_draft(conn, user.org_id, opportunity_id)
    if current and current["status"] not in queries.REPLACEABLE:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This email has already been submitted"
        )
    run = await run_queries.create_run(
        conn,
        user.org_id,
        row["project_id"],
        user.user_id,
        "outreach_draft",
        {"opportunity_id": str(opportunity_id)},
    )
    if run is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A draft is already being written here"
        )
    return RunOut(**run)


@router.patch("/drafts/{draft_id}")
async def edit_draft(
    draft_id: UUID, body: DraftUpdate, user: User, conn: Conn
) -> DraftOut:
    # A consultant's edit reruns the text checks against the draft's facts.
    require_people(user)
    draft = await queries.get_message(conn, user.org_id, draft_id)
    if draft is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Draft not found")
    o = await opportunity_queries.get_opportunity(
        conn, user.org_id, draft["opportunity_id"]
    )
    await load_editable(conn, user, o["project_id"])
    if draft["status"] not in queries.REPLACEABLE:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only a draft or a rejected email can be edited"
        )
    subject = (body.subject if body.subject is not None else draft["subject"]).strip()
    text = (body.body if body.body is not None else draft["body"]).strip()
    if not checks.usable(subject, text):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Subject and body cannot be empty"
        )
    flags = checks.all_flags(subject, text, draft["facts"])
    await queries.update_message(
        conn,
        user.org_id,
        draft_id,
        {
            "subject": subject,
            "body": text,
            "flags": flags,
            "edited_by": user.user_id,
            "edited_at": datetime.now(UTC),
            # Editing a rejected email makes it a draft again, ready to resubmit.
            "status": "draft",
        },
    )
    await opportunity_queries.add_event(
        conn, user.org_id, o["id"], "draft_edited", {"flags": len(flags)}, user.user_id
    )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "opportunity",
        o["id"],
        "edit_draft",
        after=context(o) | {"flags": len(flags)},
    )
    return DraftOut(**await queries.get_message(conn, user.org_id, draft_id))
