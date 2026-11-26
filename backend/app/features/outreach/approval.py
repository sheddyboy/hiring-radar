"""Approval and sending: draft -> pending -> approved -> sent, or rejected.

Behind the people switch, with edit rights on the opportunity's project.
Self-approval is allowed and the approver is recorded (agreed 24 Nov 2026).
Approving sends at once through integrations/mail.py, which only ever reaches
a local sandbox at a `.example` address. The recipient is the opportunity's
contact at approval; their address is read then and never stored here.
Audit rows and events carry context only, never the email text.

Follow-ups (slice 33) use the same routes. Before a follow-up is submitted,
approved or resent the stop rules run; when they stop it, the route returns
the email as `stopped` and nothing is sent. A sent email moves the sequence
on (tasks/sequence.py), and a follow-up is threaded under the first email.
"""

import logging
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.config import get_settings
from app.db import get_conn
from app.features.contacts import queries as contact_queries
from app.features.contacts.access import require_people
from app.features.contacts.blocking import blocked_reason
from app.features.contacts.routes import context
from app.features.opportunities import queries as opportunity_queries
from app.features.outreach import queries
from app.features.outreach.schemas import DraftOut, QueueItem, RejectIn
from app.features.projects.routes import load_editable
from app.features.tasks import sequence, stops
from app.integrations import mail

logger = logging.getLogger(__name__)

router = APIRouter(tags=["outreach"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

FLAGGED = "Fix or remove the flagged items before submitting"
NO_CONTACT = "Find a contact before approving: there is no one to send to"
UNSUBSCRIBED = "This contact asked not to be emailed again"


def conflict(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, detail)


async def load_message(
    conn: AsyncConnection, user: CurrentUser, message_id: UUID
) -> tuple[dict, dict]:
    # (message, opportunity) the user may act on.
    require_people(user)
    msg = await queries.get_message(conn, user.org_id, message_id)
    if msg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Email not found")
    o = await opportunity_queries.get_opportunity(
        conn, user.org_id, msg["opportunity_id"]
    )
    await load_editable(conn, user, o["project_id"])
    return msg, o


async def ensure_not_blocked(conn: AsyncConnection, org_id: UUID, o: dict) -> None:
    reason = await blocked_reason(conn, org_id, o["company_domain"], o["company_name"])
    if reason:
        raise conflict(reason)


async def recipient(conn: AsyncConnection, org_id: UUID, o: dict) -> dict:
    # The opportunity's contact, checked against the sandbox guard.
    contact = None
    if o.get("contact_id"):
        contact = await contact_queries.get_contact(conn, org_id, o["contact_id"])
    if contact is None:
        raise conflict(NO_CONTACT)
    if contact.get("unsubscribed_at"):
        raise conflict(UNSUBSCRIBED)
    settings = get_settings()
    reason = mail.refusal(settings.smtp_host, settings.outreach_from, contact["email"])
    if reason:
        raise conflict(reason)
    return contact


async def record(
    conn: AsyncConnection,
    user: CurrentUser,
    o: dict,
    kind: str,
    action: str,
    data: dict[str, Any] | None = None,
) -> None:
    await opportunity_queries.add_event(
        conn, user.org_id, o["id"], kind, data or {}, user.user_id
    )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "opportunity",
        o["id"],
        action,
        after=context(o),
    )


async def stopped_by_rules(
    conn: AsyncConnection, user: CurrentUser, msg: dict, o: dict
) -> bool:
    # For a follow-up: True when the stop rules ended it (it is now `stopped`).
    if msg["kind"] != "follow_up":
        return False
    return await stops.apply_stops(conn, user.org_id, o, user.user_id) is not None


async def mail_headers(conn: AsyncConnection, org_id: UUID, msg: dict, o: dict) -> dict:
    headers = {"X-Hiring-Radar-Opportunity": str(o["id"])}
    if msg["kind"] == "follow_up":
        first = await queries.get_draft(conn, org_id, o["id"])
        if first and first.get("smtp_message_id"):
            # Threads the follow-up under the first email.
            headers["In-Reply-To"] = first["smtp_message_id"]
            headers["References"] = first["smtp_message_id"]
    return headers


async def deliver(
    conn: AsyncConnection, user: CurrentUser, msg: dict, o: dict, contact: dict
) -> None:
    # Sends the approved email; `sent`, or stays `approved` with the error.
    try:
        message_id = await mail.send_email(
            contact["email"],
            msg["subject"],
            msg["body"],
            await mail_headers(conn, user.org_id, msg, o),
        )
    except (ValueError, RuntimeError) as exc:
        await queries.update_message(
            conn, user.org_id, msg["id"], {"send_error": str(exc)}
        )
        await opportunity_queries.add_event(
            conn, user.org_id, o["id"], "send_failed", {"error": str(exc)}, user.user_id
        )
        return
    sent_at = datetime.now(UTC)
    await queries.update_message(
        conn,
        user.org_id,
        msg["id"],
        {
            "status": "sent",
            "sent_at": sent_at,
            "smtp_message_id": message_id,
            "send_error": None,
        },
    )
    data = {"contact_id": str(contact["id"]), "job_title": contact["job_title"]}
    if msg["kind"] == "follow_up":
        data["follow_up"] = True
    await record(conn, user, o, "email_sent", "send_email", data)
    await sequence.after_send(conn, user.org_id, msg, o["id"], sent_at, user.user_id)
    logger.info("Outreach email %s sent", msg["id"])


async def fresh(conn: AsyncConnection, user: CurrentUser, message_id: UUID) -> DraftOut:
    return DraftOut(**await queries.get_message(conn, user.org_id, message_id))


@router.post("/drafts/{draft_id}/submit")
async def submit(draft_id: UUID, user: User, conn: Conn) -> DraftOut:
    msg, o = await load_message(conn, user, draft_id)
    if msg["status"] != "draft":
        raise conflict("Only a draft can be submitted")
    if msg["flags"]:
        raise conflict(FLAGGED)
    if await stopped_by_rules(conn, user, msg, o):
        return await fresh(conn, user, draft_id)
    await ensure_not_blocked(conn, user.org_id, o)
    await queries.update_message(
        conn,
        user.org_id,
        draft_id,
        {
            "status": "pending",
            "submitted_by": user.user_id,
            "submitted_at": datetime.now(UTC),
        },
    )
    await record(conn, user, o, "draft_submitted", "submit_draft")
    return await fresh(conn, user, draft_id)


@router.post("/drafts/{draft_id}/approve")
async def approve(draft_id: UUID, user: User, conn: Conn) -> DraftOut:
    # Approve and send at once. Everything submit checked is checked again,
    # since a contact, a flag or an exclusion may have changed meanwhile.
    msg, o = await load_message(conn, user, draft_id)
    if msg["status"] != "pending":
        raise conflict("Only an email waiting for approval can be approved")
    if msg["flags"]:
        raise conflict(FLAGGED)
    if await stopped_by_rules(conn, user, msg, o):
        return await fresh(conn, user, draft_id)
    await ensure_not_blocked(conn, user.org_id, o)
    contact = await recipient(conn, user.org_id, o)
    await queries.update_message(
        conn,
        user.org_id,
        draft_id,
        {
            "status": "approved",
            "decided_by": user.user_id,
            "decided_at": datetime.now(UTC),
            "contact_id": contact["id"],
        },
    )
    await record(conn, user, o, "draft_approved", "approve_draft")
    await deliver(conn, user, msg, o, contact)
    return await fresh(conn, user, draft_id)


@router.post("/drafts/{draft_id}/reject")
async def reject(draft_id: UUID, body: RejectIn, user: User, conn: Conn) -> DraftOut:
    msg, o = await load_message(conn, user, draft_id)
    if msg["status"] != "pending":
        raise conflict("Only an email waiting for approval can be rejected")
    await queries.update_message(
        conn,
        user.org_id,
        draft_id,
        {
            "status": "rejected",
            "decided_by": user.user_id,
            "decided_at": datetime.now(UTC),
            "decision_comment": " ".join(body.comment.split()),
        },
    )
    await record(conn, user, o, "draft_rejected", "reject_draft")
    return await fresh(conn, user, draft_id)


@router.post("/drafts/{draft_id}/send")
async def retry_send(draft_id: UUID, user: User, conn: Conn) -> DraftOut:
    msg, o = await load_message(conn, user, draft_id)
    if msg["status"] != "approved" or not msg["send_error"]:
        raise conflict("Only an approved email whose send failed can be sent again")
    if await stopped_by_rules(conn, user, msg, o):
        return await fresh(conn, user, draft_id)
    await ensure_not_blocked(conn, user.org_id, o)
    contact = await recipient(conn, user.org_id, o)
    await deliver(conn, user, msg, o, contact)
    return await fresh(conn, user, draft_id)


@router.get("/outreach")
async def queue(
    user: User,
    conn: Conn,
    status_filter: Annotated[
        Literal["pending", "approved", "sent", "rejected"], Query(alias="status")
    ] = "pending",
) -> list[QueueItem]:
    # Any org member may see the queue; acting needs edit rights.
    require_people(user)
    rows = await queries.list_queue(conn, user.org_id, status_filter)
    return [QueueItem(**r) for r in rows]
