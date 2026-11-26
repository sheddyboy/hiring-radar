"""The candidate pool: anonymised profiles outreach leads with.

Behind the people switch: every route answers 404 unless the setting is on
and the org is a demo org. Anyone in the org lists them; only the creator or
an admin edits, archives or restores (the templates rule). Audit rows carry
the headline only, never the profile text.
"""

import logging
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.candidates import queries
from app.features.candidates.schemas import (
    CandidateCreate,
    CandidateOut,
    CandidateUpdate,
)
from app.features.contacts.access import require_people

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/candidates", tags=["candidates"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


async def load_candidate(
    conn: AsyncConnection, user: CurrentUser, candidate_id: UUID
) -> dict:
    require_people(user)
    row = await queries.get_candidate(conn, user.org_id, candidate_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Candidate not found")
    return row


async def load_editable(
    conn: AsyncConnection, user: CurrentUser, candidate_id: UUID
) -> dict:
    row = await load_candidate(conn, user, candidate_id)
    if user.role != "admin" and row["created_by"] != user.user_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only its creator or an admin can change it"
        )
    return row


@router.get("")
async def list_all(
    user: User,
    conn: Conn,
    status_filter: Annotated[
        Literal["active", "archived"], Query(alias="status")
    ] = "active",
) -> list[CandidateOut]:
    require_people(user)
    rows = await queries.list_candidates(conn, user.org_id, status_filter)
    return [CandidateOut(**r) for r in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(body: CandidateCreate, user: User, conn: Conn) -> CandidateOut:
    require_people(user)
    values = body.model_dump()
    cid = await queries.create_candidate(conn, user.org_id, user.user_id, values)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "candidate",
        cid,
        "create",
        after={"headline": values["headline"]},
    )
    logger.info("Created candidate %s", cid)
    return CandidateOut(**await load_candidate(conn, user, cid))


@router.patch("/{candidate_id}")
async def edit(
    candidate_id: UUID, body: CandidateUpdate, user: User, conn: Conn
) -> CandidateOut:
    row = await load_editable(conn, user, candidate_id)
    values = body.model_dump(exclude_unset=True)
    await queries.update_candidate(conn, user.org_id, candidate_id, values)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "candidate",
        candidate_id,
        "update",
        before={"headline": row["headline"]},
        after={
            "headline": values.get("headline", row["headline"]),
            "fields": sorted(values),
        },
    )
    return CandidateOut(**await load_candidate(conn, user, candidate_id))


async def set_status(
    conn: AsyncConnection, user: CurrentUser, candidate_id: UUID, new: str
) -> CandidateOut:
    row = await load_editable(conn, user, candidate_id)
    if row["status"] != new:
        await queries.update_candidate(conn, user.org_id, candidate_id, {"status": new})
        action = "archive" if new == "archived" else "restore"
        await write_audit(
            conn,
            user.org_id,
            user.user_id,
            "candidate",
            candidate_id,
            action,
            after={"headline": row["headline"]},
        )
    return CandidateOut(**await load_candidate(conn, user, candidate_id))


@router.post("/{candidate_id}/archive")
async def archive(candidate_id: UUID, user: User, conn: Conn) -> CandidateOut:
    # Archived candidates are never matched; existing picks keep them.
    return await set_status(conn, user, candidate_id, "archived")


@router.post("/{candidate_id}/restore")
async def restore(candidate_id: UUID, user: User, conn: Conn) -> CandidateOut:
    return await set_status(conn, user, candidate_id, "active")
