"""GET /activity: what the background worker is doing for the org, what failed
lately and when each active project's discovery and refresh are next due.
GET /activity/schedule-check: what the check would queue and its Exa estimate.
POST /activity/schedule-check: queue the org's due runs now."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app import cron
from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.config import get_settings
from app.db import get_conn
from app.features.activity import check_preview, queries
from app.features.activity.schemas import (
    ActivityOut,
    ActivityRunOut,
    CancelQueuedOut,
    CheckPreviewOut,
    CompanyScheduleOut,
    ProjectScheduleOut,
    ScheduleCheckOut,
    ScheduleItemOut,
    WorkerOut,
)
from app.features.demo.server import require_run_server
from app.features.runs import queries as run_queries
from app.features.schedules import queries as schedule_queries
from app.features.schedules.rules import company_schedule_for, schedule_for
from app.features.spend import queries as spend

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/activity", tags=["activity"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

# A worker unseen for this many heartbeats counts as gone.
MISSED_BEATS = 3


def worker_status(last_seen_at: datetime | None, now: datetime) -> WorkerOut:
    window = timedelta(seconds=get_settings().worker_heartbeat_seconds * MISSED_BEATS)
    online = last_seen_at is not None and now - last_seen_at <= window
    return WorkerOut(online=online, last_seen_at=last_seen_at)


def project_schedule(row: dict, now: datetime) -> ProjectScheduleOut:
    # The same rules the scheduler acts on, so the page and it never disagree.
    return ProjectScheduleOut(
        project_id=row["id"],
        project_name=row["name"],
        discovery=ScheduleItemOut(**schedule_for(row, "discovery", now)),
        refresh=ScheduleItemOut(**schedule_for(row, "refresh", now)),
        signals=ScheduleItemOut(**schedule_for(row, "signals", now)),
    )


def company_schedule(row: dict, now: datetime) -> CompanyScheduleOut:
    return CompanyScheduleOut(
        company_id=row["id"],
        company_name=row["name"],
        **company_schedule_for(row, now),
    )


@router.get("")
async def get_activity(user: User, conn: Conn) -> ActivityOut:
    now = datetime.now(UTC)
    active = await queries.list_active_runs(conn, user.org_id)
    failures = await queries.list_recent_failures(conn, user.org_id)
    schedule = await schedule_queries.list_project_schedules(conn, user.org_id)
    company_rows = await schedule_queries.list_company_schedules(conn, user.org_id)
    return ActivityOut(
        worker=worker_status(await run_queries.latest_worker_beat(conn), now),
        schedule_check_seconds=get_settings().schedule_check_seconds,
        schedules_enabled=get_settings().schedules_enabled,
        active=[ActivityRunOut(**row) for row in active],
        recent_failures=[ActivityRunOut(**row) for row in failures],
        last_system_run_at=await queries.last_system_run_at(conn, user.org_id),
        schedule=[project_schedule(row, now) for row in schedule],
        company_schedule=[company_schedule(row, now) for row in company_rows],
    )


@router.get("/schedule-check")
async def schedule_check_preview(user: User, conn: Conn) -> CheckPreviewOut:
    # What the check below would queue and its Exa estimate; queues nothing.
    now = datetime.now(UTC)
    due = await cron.due_project_runs(conn, user.org_id, now)
    hosts = await cron.due_company_hosts(conn, user.org_id, now)
    projects = await schedule_queries.list_project_schedules(conn, user.org_id)
    active = await queries.list_active_runs(conn, user.org_id)
    out = check_preview.preview(
        due,
        hosts,
        {(r["project_id"], r["kind"]) for r in active},
        {p["id"]: p["name"] for p in projects},
        await spend.month_spend(conn, user.org_id, now),
        await spend.monthly_cap(conn, user.org_id),
        get_settings(),
    )
    return CheckPreviewOut(**out)


@router.post("/schedule-check")
async def schedule_check(user: User, conn: Conn) -> ScheduleCheckOut:
    # The same check the worker runs on its own, for this org only. It queues
    # only what is due, so any member may run it. Not on a server whose worker
    # would never take the runs (demo/server.py).
    require_run_server(user)
    counts = await cron.queue_due(conn, user.org_id)
    await write_audit(
        conn, user.org_id, user.user_id, "schedule", user.org_id, "check", after=counts
    )
    logger.info("Schedule check from the Activity page: %s", cron.describe(counts))
    return ScheduleCheckOut(**counts)


@router.post("/cancel-queued")
async def cancel_queued(user: User, conn: Conn) -> CancelQueuedOut:
    # Every project in the org, so admins only. Running runs carry on.
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can do this")
    ids = await run_queries.cancel_queued_runs(conn, user.org_id)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "schedule",
        user.org_id,
        "cancel_queued",
        after={"run_ids": [str(run_id) for run_id in ids]},
    )
    logger.info("Cancelled %d queued runs from the Activity page", len(ids))
    return CancelQueuedOut(cancelled=len(ids))
