"""Picking the candidate an opportunity leads with.

`POST /opportunities/{id}/candidate/match` queues the candidate_match run;
`PUT /opportunities/{id}/candidate` is a consultant's own choice, which the run
never replaces. Both need people features and edit rights on the project.
"""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.candidates import queries
from app.features.candidates.schemas import CandidateChoice, CandidatePickOut
from app.features.contacts.routes import context, load_editable_opportunity
from app.features.demo.server import require_run_server
from app.features.opportunities import queries as opportunity_queries
from app.features.runs import queries as run_queries
from app.features.runs.schemas import RunOut

logger = logging.getLogger(__name__)

router = APIRouter(tags=["candidates"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


@router.post(
    "/opportunities/{opportunity_id}/candidate/match",
    status_code=status.HTTP_201_CREATED,
)
async def match(opportunity_id: UUID, user: User, conn: Conn) -> RunOut:
    row = await load_editable_opportunity(conn, user, opportunity_id)
    require_run_server(user)
    run = await run_queries.create_run(
        conn,
        user.org_id,
        row["project_id"],
        user.user_id,
        "candidate_match",
        {"opportunity_id": str(opportunity_id)},
    )
    if run is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A candidate match is already running here"
        )
    return RunOut(**run)


@router.put("/opportunities/{opportunity_id}/candidate")
async def choose(
    opportunity_id: UUID, body: CandidateChoice, user: User, conn: Conn
) -> CandidatePickOut:
    row = await load_editable_opportunity(conn, user, opportunity_id)
    candidate = await queries.get_candidate(conn, user.org_id, body.candidate_id)
    if candidate is None or candidate["status"] != "active":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Not an active candidate"
        )
    before = await queries.get_pick(conn, user.org_id, opportunity_id)
    values = {
        "candidate_id": candidate["id"],
        "score": None,
        "reasons": [],
        "source": "consultant",
        "run_id": None,
    }
    await queries.save_pick(
        conn, user.org_id, opportunity_id, values, over_consultant=True
    )
    data = {"candidate_id": str(candidate["id"]), "headline": candidate["headline"]}
    await opportunity_queries.add_event(
        conn, user.org_id, opportunity_id, "candidate_chosen", data, user.user_id
    )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "opportunity",
        opportunity_id,
        "choose_candidate",
        before=context(row) | {"headline": before["headline"] if before else None},
        after=context(row) | {"headline": candidate["headline"]},
    )
    return CandidatePickOut(**await queries.get_pick(conn, user.org_id, opportunity_id))
