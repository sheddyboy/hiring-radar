"""Contacts: the person holding an opportunity's hiring manager role.

Every route answers 404 unless people features are allowed (the setting is on
and the org is a demo org). Names and emails are returned to the page but
never written to logs, audit rows or timeline events, which carry the contact
id and job title only.
"""

import logging
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.config import get_settings
from app.db import get_conn
from app.features.companies import queries as company_queries
from app.features.companies.routes import load_company
from app.features.contacts import queries
from app.features.contacts.access import require_people
from app.features.contacts.blocking import blocked_reason
from app.features.contacts.schemas import ContactChoice, ContactOut, LookupOut
from app.features.opportunities import queries as opportunity_queries
from app.features.opportunities.routes import load_opportunity
from app.features.projects.routes import load_editable
from app.integrations import contacts as provider

logger = logging.getLogger(__name__)

router = APIRouter(tags=["contacts"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


async def load_editable_opportunity(
    conn: AsyncConnection, user: CurrentUser, opportunity_id: UUID
) -> dict:
    require_people(user)
    row = await load_opportunity(conn, user, opportunity_id)
    await load_editable(conn, user, row["project_id"])
    return row


def context(row: dict) -> dict[str, Any]:
    # Where a change happened, for audit rows; never the person's name.
    return {
        "project_id": row["project_id"],
        "company_id": row["company_id"],
        "company_name": row["company_name"],
        "vacancy_title": row["vacancy_title"],
    }


@router.post("/opportunities/{opportunity_id}/contact/lookup")
async def lookup(opportunity_id: UUID, user: User, conn: Conn) -> LookupOut:
    row = await load_editable_opportunity(conn, user, opportunity_id)
    company = await company_queries.get_company(conn, user.org_id, row["company_id"])
    reason = await blocked_reason(conn, user.org_id, company["domain"], company["name"])
    if reason:
        raise HTTPException(status.HTTP_409_CONFLICT, reason)
    if not row["hiring_manager_role"]:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Work out the likely hiring manager first"
        )
    roles = [row["hiring_manager_role"], *row["hiring_manager_alternatives"]]
    try:
        people = await provider.find_people(company["domain"], roles)
    except ValueError:
        # The fake provider serves fictional .example companies only.
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Contacts are only available for the fictional demo companies",
        ) from None
    source = get_settings().contact_provider
    stored = await queries.upsert_contacts(
        conn, user.org_id, row["company_id"], people, source, user.user_id
    )
    chosen = row["contact_id"]
    if chosen is None and stored:
        chosen = stored[0]["id"]
        await opportunity_queries.update_opportunity(
            conn, user.org_id, opportunity_id, {"contact_id": chosen}
        )
    if stored:
        # The best match: the one linked when the opportunity had nobody yet.
        best = stored[0]
        event = {"contact_id": str(best["id"]), "job_title": best["job_title"]}
        await opportunity_queries.add_event(
            conn,
            user.org_id,
            opportunity_id,
            "contact_found",
            event | {"found": len(stored)},
            user.user_id,
        )
    else:
        await opportunity_queries.add_event(
            conn,
            user.org_id,
            opportunity_id,
            "contact_not_found",
            {"roles": roles},
            user.user_id,
        )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "opportunity",
        opportunity_id,
        "find_contact",
        after=context(row) | {"found": len(stored), "contact_id": chosen},
    )
    logger.info(
        "Contact lookup for opportunity %s found %s", opportunity_id, len(stored)
    )
    contact = await queries.get_contact(conn, user.org_id, chosen) if chosen else None
    return LookupOut(
        contact=ContactOut(**contact) if contact else None,
        found=[ContactOut(**c) for c in stored],
    )


@router.put("/opportunities/{opportunity_id}/contact")
async def choose(
    opportunity_id: UUID, body: ContactChoice, user: User, conn: Conn
) -> LookupOut:
    # Link another person at the same company, or none.
    row = await load_editable_opportunity(conn, user, opportunity_id)
    contact = None
    if body.contact_id is not None:
        contact = await queries.get_contact(conn, user.org_id, body.contact_id)
        if contact is None or contact["company_id"] != row["company_id"]:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a contact at this company"
            )
    if body.contact_id != row["contact_id"]:
        await opportunity_queries.update_opportunity(
            conn, user.org_id, opportunity_id, {"contact_id": body.contact_id}
        )
        kind, data = (
            (
                "contact_chosen",
                {"contact_id": str(contact["id"]), "job_title": contact["job_title"]},
            )
            if contact
            else ("contact_unlinked", {})
        )
        await opportunity_queries.add_event(
            conn, user.org_id, opportunity_id, kind, data, user.user_id
        )
        await write_audit(
            conn,
            user.org_id,
            user.user_id,
            "opportunity",
            opportunity_id,
            "choose_contact",
            before=context(row) | {"contact_id": row["contact_id"]},
            after=context(row) | {"contact_id": body.contact_id},
        )
    found = await queries.list_company_contacts(conn, user.org_id, row["company_id"])
    return LookupOut(
        contact=ContactOut(**contact) if contact else None,
        found=[ContactOut(**c) for c in found],
    )


@router.get("/companies/{company_id}/contacts")
async def list_for_company(
    company_id: UUID, user: User, conn: Conn
) -> list[ContactOut]:
    require_people(user)
    await load_company(conn, user, company_id)
    rows = await queries.list_company_contacts(conn, user.org_id, company_id)
    return [ContactOut(**r) for r in rows]


@router.delete("/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(contact_id: UUID, user: User, conn: Conn) -> Response:
    # Erases the person: their row goes and every opportunity unlinks. Like
    # other company-level edits (aliases), any org member may do it.
    require_people(user)
    contact = await queries.get_contact(conn, user.org_id, contact_id)
    if contact is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contact not found")
    linked = await queries.opportunities_with_contact(conn, user.org_id, contact_id)
    await queries.delete_contact(conn, user.org_id, contact_id)
    for o in linked:
        await opportunity_queries.add_event(
            conn,
            user.org_id,
            o["id"],
            "contact_removed",
            {"job_title": contact["job_title"]},
            user.user_id,
        )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "contact",
        contact_id,
        "delete",
        before={"company_id": contact["company_id"], "job_title": contact["job_title"]},
    )
    logger.info("Contact %s removed", contact_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
