from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    delete,
    func,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.accounts.queries import mode_org_ids
from app.features.runs.tables import run_events, runs, worker_heartbeats

EVENTS_PER_POLL = 500


async def create_run(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    created_by: UUID | None,
    kind: str,
    payload: dict[str, Any],
) -> dict | None:
    # Returns None when the project already has a queued or running run of this kind.
    stmt = (
        insert(runs)
        .values(
            org_id=org_id,
            project_id=project_id,
            created_by=created_by,
            kind=kind,
            payload=payload,
        )
        .on_conflict_do_nothing(
            index_elements=["project_id", "kind"],
            index_where=text("status IN ('queued', 'running')"),
        )
        .returning(*runs.c)
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def get_run(conn: AsyncConnection, org_id: UUID, run_id: UUID) -> dict | None:
    stmt = select(runs).where(runs.c.org_id == org_id, runs.c.id == run_id)
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def list_runs(
    conn: AsyncConnection, org_id: UUID, project_id: UUID
) -> list[dict]:
    stmt = (
        select(runs)
        .where(runs.c.org_id == org_id, runs.c.project_id == project_id)
        .order_by(runs.c.created_at.desc())
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def claim_next_run(conn: AsyncConnection) -> dict | None:
    # The worker serves every org of its mode (demo or real), so this is the
    # one query without a single-org filter. SKIP LOCKED lets several workers
    # claim different runs without waiting.
    next_id = (
        select(runs.c.id)
        .where(runs.c.status == "queued", runs.c.org_id.in_(mode_org_ids()))
        .order_by(runs.c.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    stmt = (
        update(runs)
        .where(runs.c.id == next_id)
        .values(status="running", started_at=func.now())
        .returning(*runs.c)
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def finish_run(
    conn: AsyncConnection, org_id: UUID, run_id: UUID, stats: dict[str, Any]
) -> None:
    stmt = (
        update(runs)
        .where(runs.c.org_id == org_id, runs.c.id == run_id)
        .values(status="done", stats=stats, finished_at=func.now())
    )
    await conn.execute(stmt)


async def fail_run(
    conn: AsyncConnection, org_id: UUID, run_id: UUID, error: str
) -> None:
    stmt = (
        update(runs)
        .where(runs.c.org_id == org_id, runs.c.id == run_id)
        .values(status="failed", error=error, finished_at=func.now())
    )
    await conn.execute(stmt)


async def cancel_run(conn: AsyncConnection, org_id: UUID, run_id: UUID) -> dict | None:
    # Only a queued run: None when it is gone, finished or a worker claimed it.
    stmt = (
        update(runs)
        .where(runs.c.org_id == org_id, runs.c.id == run_id, runs.c.status == "queued")
        .values(status="cancelled", finished_at=func.now())
        .returning(*runs.c)
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def cancel_queued_runs(conn: AsyncConnection, org_id: UUID) -> list[UUID]:
    stmt = (
        update(runs)
        .where(runs.c.org_id == org_id, runs.c.status == "queued")
        .values(status="cancelled", finished_at=func.now())
        .returning(runs.c.id)
    )
    return list((await conn.execute(stmt)).scalars())


async def list_events_after(
    conn: AsyncConnection, org_id: UUID, run_id: UUID, after_id: int
) -> list[dict]:
    stmt = (
        select(run_events)
        .where(
            run_events.c.org_id == org_id,
            run_events.c.run_id == run_id,
            run_events.c.id > after_id,
        )
        .order_by(run_events.c.id)
        .limit(EVENTS_PER_POLL)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def beat_worker(conn: AsyncConnection, worker_id: str) -> None:
    stmt = (
        insert(worker_heartbeats)
        .values(worker_id=worker_id)
        .on_conflict_do_update(
            index_elements=["worker_id"], set_={"last_seen_at": func.now()}
        )
    )
    await conn.execute(stmt)


async def delete_worker(conn: AsyncConnection, worker_id: str) -> None:
    stmt = delete(worker_heartbeats).where(worker_heartbeats.c.worker_id == worker_id)
    await conn.execute(stmt)


async def latest_worker_beat(conn: AsyncConnection) -> datetime | None:
    # Not org-filtered: workers serve every org and the table holds no org data.
    stmt = select(func.max(worker_heartbeats.c.last_seen_at))
    return (await conn.execute(stmt)).scalar_one_or_none()
