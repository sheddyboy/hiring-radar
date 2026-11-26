"""Opportunities: a project pursuing a company through a vacancy or a signal.

Anyone in the org reads them; project members (or an admin) create and change
them. Changes go to the opportunity's timeline and to audit_log, naming the
project and company so their History tabs show them.
"""

import logging
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.candidates import queries as candidate_queries
from app.features.candidates.schemas import CandidatePickOut
from app.features.companies.routes import load_project_company
from app.features.contacts import queries as contact_queries
from app.features.contacts.access import people_allowed
from app.features.contacts.blocking import blocked_reason
from app.features.contacts.schemas import ContactOut
from app.features.demo.server import require_run_server
from app.features.opportunities import queries
from app.features.opportunities.schemas import (
    OpportunityCreate,
    OpportunityDetail,
    OpportunityEventOut,
    OpportunityOut,
    OpportunityUpdate,
)
from app.features.outreach import queries as outreach_queries
from app.features.outreach.schemas import DraftOut
from app.features.projects.routes import load_editable, load_project
from app.features.replies import queries as reply_queries
from app.features.replies.schemas import ReplyOut, reply_out
from app.features.runs import queries as run_queries
from app.features.signals import queries as signal_queries
from app.features.tasks import queries as task_queries
from app.features.tasks.schemas import TaskOut
from app.features.vacancies.routes import load_project_vacancy

logger = logging.getLogger(__name__)

router = APIRouter(tags=["opportunities"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


async def load_opportunity(
    conn: AsyncConnection, user: CurrentUser, opportunity_id: UUID
) -> dict:
    row = await queries.get_opportunity(conn, user.org_id, opportunity_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Opportunity not found")
    return row


async def source_of(
    conn: AsyncConnection, user: CurrentUser, project_id: UUID, body: OpportunityCreate
) -> dict[str, Any]:
    # The company and a short label for what is pursued. A vacancy must be in
    # the project; a signal must be at one of the project's companies.
    if body.vacancy_id is not None:
        vacancy = await load_project_vacancy(conn, user, project_id, body.vacancy_id)
        return {
            "company_id": vacancy["company_id"],
            "company_name": vacancy["company_name"],
            "vacancy_title": vacancy["title"],
        }
    signal = await signal_queries.get_signal(conn, user.org_id, body.signal_id)
    if signal is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Signal not found")
    company = await load_project_company(conn, user, project_id, signal["company_id"])
    return {
        "company_id": signal["company_id"],
        "company_name": company["name"],
        "signal_summary": signal["summary"],
    }


@router.post(
    "/projects/{project_id}/opportunities", status_code=status.HTTP_201_CREATED
)
async def create(
    project_id: UUID,
    body: OpportunityCreate,
    user: User,
    conn: Conn,
    response: Response,
) -> OpportunityOut:
    # Pursuing again returns the existing opportunity (200), never a second one.
    require_run_server(user)
    await load_editable(conn, user, project_id)
    source = await source_of(conn, user, project_id, body)
    keys = (body.vacancy_id, body.signal_id)
    existing = await queries.find_opportunity(conn, user.org_id, project_id, *keys)
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return OpportunityOut(**existing)
    values = {
        "project_id": project_id,
        "company_id": source["company_id"],
        "vacancy_id": body.vacancy_id,
        "signal_id": body.signal_id,
        "created_by": user.user_id,
    }
    new_id = await queries.insert_opportunity(conn, user.org_id, values)
    if new_id is None:
        # Another request made it between our check and insert.
        row = await queries.find_opportunity(conn, user.org_id, project_id, *keys)
        response.status_code = status.HTTP_200_OK
        return OpportunityOut(**row)
    # What was pursued, for the timeline; the audit row also names the company.
    label = {k: v for k, v in source.items() if k not in ("company_id", "company_name")}
    await queries.add_event(conn, user.org_id, new_id, "created", label, user.user_id)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "opportunity",
        new_id,
        "create",
        after=values | label | {"company_name": source["company_name"]},
    )
    # One run fills every blank opportunity in the project; if one is already
    # active it picks this one up when it reads its list again.
    await run_queries.create_run(
        conn, user.org_id, project_id, user.user_id, "hiring_manager", {}
    )
    logger.info("Opportunity %s created", new_id)
    return OpportunityOut(**await queries.get_opportunity(conn, user.org_id, new_id))


@router.get("/projects/{project_id}/opportunities")
async def list_for_project(
    project_id: UUID, user: User, conn: Conn
) -> list[OpportunityOut]:
    await load_project(conn, user, project_id)
    rows = await queries.list_project_opportunities(conn, user.org_id, project_id)
    return [OpportunityOut(**row) for row in rows]


async def detail(
    conn: AsyncConnection, user: CurrentUser, row: dict
) -> OpportunityDetail:
    events = await queries.list_events(conn, user.org_id, row["id"])
    contact = blocked = candidate = draft = None
    tasks: list[TaskOut] = []
    follow_ups: list[DraftOut] = []
    replies: list[ReplyOut] = []
    if people_allowed(user):
        replies = [
            reply_out(r)
            for r in await reply_queries.opportunity_replies(
                conn, user.org_id, row["id"]
            )
        ]
        tasks = [
            TaskOut(**t)
            for t in await task_queries.opportunity_tasks(conn, user.org_id, row["id"])
        ]
        follow_ups = [
            DraftOut(**m)
            for m in await outreach_queries.opportunity_messages(
                conn, user.org_id, row["id"]
            )
            if m["kind"] == "follow_up"
        ]
        pick = await candidate_queries.get_pick(conn, user.org_id, row["id"])
        candidate = CandidatePickOut(**pick) if pick else None
        found = await outreach_queries.get_draft(conn, user.org_id, row["id"])
        draft = DraftOut(**found) if found else None
        if row.get("contact_id"):
            found = await contact_queries.get_contact(
                conn, user.org_id, row["contact_id"]
            )
            contact = ContactOut(**found) if found else None
        blocked = await blocked_reason(
            conn, user.org_id, row["company_domain"], row["company_name"]
        )
    return OpportunityDetail(
        **row,
        events=[OpportunityEventOut(**e) for e in events],
        contact=contact,
        contact_blocked=blocked,
        candidate=candidate,
        draft=draft,
        tasks=tasks,
        follow_ups=follow_ups,
        replies=replies,
    )


@router.get("/opportunities/{opportunity_id}")
async def get_one(opportunity_id: UUID, user: User, conn: Conn) -> OpportunityDetail:
    return await detail(conn, user, await load_opportunity(conn, user, opportunity_id))


def changes(row: dict, body: OpportunityUpdate) -> tuple[dict, list[tuple[str, dict]]]:
    # Column values and timeline events for what actually changes. A
    # consultant's role replaces the model's guess, so its reason and
    # confidence no longer apply.
    values: dict[str, Any] = {}
    events: list[tuple[str, dict]] = []
    role = body.hiring_manager_role
    if role is not None and role != row["hiring_manager_role"]:
        values |= {
            "hiring_manager_role": role,
            "hiring_manager_source": "consultant",
            "hiring_manager_reason": None,
            "hiring_manager_confidence": None,
        }
        before = {"before": row["hiring_manager_role"], "after": role}
        events.append(("hiring_manager_corrected", before))
    if body.stage is not None and body.stage != row["stage"]:
        values["stage"] = body.stage
        events.append(("stage_changed", {"before": row["stage"], "after": body.stage}))
    return values, events


@router.patch("/opportunities/{opportunity_id}")
async def update(
    opportunity_id: UUID, body: OpportunityUpdate, user: User, conn: Conn
) -> OpportunityDetail:
    row = await load_opportunity(conn, user, opportunity_id)
    await load_editable(conn, user, row["project_id"])
    values, events = changes(row, body)
    if not values:
        return await detail(conn, user, row)
    names = {
        "project_id": row["project_id"],
        "company_id": row["company_id"],
        "company_name": row["company_name"],
        "vacancy_title": row["vacancy_title"],
    }
    before = names | {k: row[k] for k in values}
    await queries.update_opportunity(conn, user.org_id, opportunity_id, values)
    for kind, data in events:
        await queries.add_event(
            conn, user.org_id, opportunity_id, kind, data, user.user_id
        )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "opportunity",
        opportunity_id,
        "update",
        before=before,
        after=names | values,
    )
    updated = await queries.get_opportunity(conn, user.org_id, opportunity_id)
    return await detail(conn, user, updated)
