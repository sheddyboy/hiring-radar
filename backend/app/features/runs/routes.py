import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user, get_stream_user
from app.config import get_settings
from app.db import get_conn, open_conn
from app.features.demo.limits import UNAVAILABLE, demo_refuses
from app.features.demo.server import require_run_server
from app.features.projects.routes import load_editable, load_project
from app.features.runs import queries
from app.features.runs.schemas import RunCreate, RunOut
from app.streaming import KEEPALIVE, emit_event, format_sse
from app.worker import RUN_HANDLERS

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/runs", tags=["runs"])

User = Annotated[CurrentUser, Depends(get_current_user)]
StreamUser = Annotated[CurrentUser, Depends(get_stream_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

FINISHED = ("done", "failed", "cancelled")
KEEPALIVE_SECONDS = 15.0


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(body: RunCreate, user: User, conn: Conn) -> RunOut:
    if body.kind not in RUN_HANDLERS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown run kind")
    require_run_server(user)
    if demo_refuses(body.kind):
        raise HTTPException(status.HTTP_409_CONFLICT, UNAVAILABLE)
    await load_editable(conn, user, body.project_id)
    run = await queries.create_run(
        conn, user.org_id, body.project_id, user.user_id, body.kind, body.payload
    )
    if run is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A run of this kind is active")
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "run",
        run["id"],
        "create",
        after={"project_id": body.project_id, "kind": body.kind},
    )
    logger.info("Queued %s run %s", body.kind, run["id"])
    return RunOut(**run)


@router.get("")
async def list_all(
    user: User, conn: Conn, project_id: Annotated[UUID, Query()]
) -> list[RunOut]:
    await load_project(conn, user, project_id)
    rows = await queries.list_runs(conn, user.org_id, project_id)
    return [RunOut(**row) for row in rows]


@router.get("/{run_id}")
async def get_one(run_id: UUID, user: User, conn: Conn) -> RunOut:
    run = await queries.get_run(conn, user.org_id, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
    return RunOut(**run)


@router.post("/{run_id}/cancel")
async def cancel(run_id: UUID, user: User, conn: Conn) -> RunOut:
    # Cancelling needs the same rights as starting a run on the project.
    run = await queries.get_run(conn, user.org_id, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
    await load_editable(conn, user, run["project_id"])
    cancelled = await queries.cancel_run(conn, user.org_id, run_id)
    if cancelled is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only queued runs can be cancelled"
        )
    await emit_event(
        conn, user.org_id, run_id, "cancelled", f"Cancelled by {user.full_name}"
    )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "run",
        run_id,
        "cancel",
        after={"kind": run["kind"]},
    )
    logger.info("Cancelled %s run %s", run["kind"], run_id)
    return RunOut(**cancelled)


async def event_stream(org_id: UUID, run_id: UUID, after_id: int) -> AsyncIterator[str]:
    poll_seconds = get_settings().sse_poll_seconds
    idle = 0.0
    while True:
        # Status before events: the worker writes its last event before the final
        # status, so a finished status means every event is already visible.
        async with open_conn() as conn:
            run = await queries.get_run(conn, org_id, run_id)
            events = await queries.list_events_after(conn, org_id, run_id, after_id)
        for event in events:
            yield format_sse(event)
            after_id = event["id"]
        if run is None or (run["status"] in FINISHED and not events):
            return
        idle = 0.0 if events else idle + poll_seconds
        if idle >= KEEPALIVE_SECONDS:
            yield KEEPALIVE
            idle = 0.0
        if not events:
            await asyncio.sleep(poll_seconds)


@router.get("/{run_id}/events")
async def stream_events(
    run_id: UUID,
    user: StreamUser,
    last_event_id: Annotated[int, Header(ge=0)] = 0,
) -> StreamingResponse:
    # No request-scoped connection here: each poll opens a short transaction.
    async with open_conn() as conn:
        run = await queries.get_run(conn, user.org_id, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found")
    return StreamingResponse(
        event_stream(user.org_id, run_id, last_event_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
