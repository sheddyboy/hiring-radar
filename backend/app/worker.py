"""Background worker: claims queued runs and calls their handler.

uv run python -m app.worker
"""

import asyncio
import json
import logging
import os
import signal
import socket
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from app import cron
from app.config import get_settings
from app.db import get_engine, open_conn
from app.features.accounts.queries import mode_org_ids
from app.features.candidates import candidate_match
from app.features.companies.discovery import handler as discovery
from app.features.companies.enrichment import handler as enrichment
from app.features.demo.limits import UNAVAILABLE, demo_refuses
from app.features.opportunities import hiring_manager
from app.features.outreach import draft as outreach_draft
from app.features.replies import classify as reply_classify
from app.features.research import handler as research
from app.features.runs import demo, llm_demo, queries
from app.features.signals import handler as signals
from app.features.tasks import follow_up, stops
from app.features.vacancies import refresh
from app.integrations.http import close_http_client
from app.logging import org_id_var, project_id_var, run_id_var, setup_logging
from app.streaming import emit_event
from app.tracing import (
    run_trace_context,
    set_output,
    setup_tracing,
    shutdown_tracing,
)

logger = logging.getLogger(__name__)

Handler = Callable[[AsyncConnection, dict[str, Any]], Awaitable[dict[str, Any]]]

# One entry per background job kind. New job = one handler function and one line.
RUN_HANDLERS: dict[str, Handler] = {
    "demo": demo.run,
    "llm_demo": llm_demo.run,
    "discovery": discovery.run,
    "refresh": refresh.run,
    "enrich": enrichment.run,
    "signals": signals.run,
    "research": research.run,
    "hiring_manager": hiring_manager.run,
    "candidate_match": candidate_match.run,
    "outreach_draft": outreach_draft.run,
    "follow_up_draft": follow_up.run,
    "reply_classify": reply_classify.run,
}

MAX_ERROR_LENGTH = 500


async def execute(conn: AsyncConnection, run: dict[str, Any]) -> None:
    org_id, run_id = run["org_id"], run["id"]
    await emit_event(conn, org_id, run_id, "started", f"Started {run['kind']} run")
    try:
        handler = RUN_HANDLERS.get(run["kind"])
        if handler is None:
            raise ValueError(f"Unknown run kind: {run['kind']}")
        if demo_refuses(run["kind"]):
            raise ValueError(UNAVAILABLE)
        with run_trace_context(run) as span:
            stats = await handler(conn, run)
            set_output(span, json.dumps(stats, default=str))
    except Exception as exc:
        logger.error("Run failed", exc_info=True)
        error = (str(exc) or type(exc).__name__)[:MAX_ERROR_LENGTH]
        # Event first, then status: a stream that sees 'failed' has every event.
        await emit_event(conn, org_id, run_id, "failed", "Run failed", {"error": error})
        await queries.fail_run(conn, org_id, run_id, error)
        return
    await emit_event(conn, org_id, run_id, "done", "Run finished", stats)
    await queries.finish_run(conn, org_id, run_id, stats)
    logger.info("Run done: %s", stats)


async def process_run(run: dict[str, Any]) -> None:
    tokens = [
        (run_id_var, run_id_var.set(str(run["id"]))),
        (org_id_var, org_id_var.set(str(run["org_id"]))),
        (project_id_var, project_id_var.set(str(run["project_id"]))),
    ]
    try:
        logger.info("Run started: %s", run["kind"])
        async with get_engine().connect() as raw:
            conn = await raw.execution_options(isolation_level="AUTOCOMMIT")
            await execute(conn, run)
    finally:
        for var, token in tokens:
            var.reset(token)


async def claim() -> dict[str, Any] | None:
    async with open_conn() as conn:
        return await queries.claim_next_run(conn)


def worker_name() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


async def heartbeat(worker_id: str, stop: asyncio.Event, every: float) -> None:
    # Runs beside the claim loop, so it keeps beating through a long run.
    while not stop.is_set():
        try:
            async with open_conn() as conn:
                await queries.beat_worker(conn, worker_id)
        except Exception:
            logger.warning("Heartbeat failed", exc_info=True)
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), every)
    with suppress(Exception):
        async with open_conn() as conn:
            await queries.delete_worker(conn, worker_id)


async def schedule_loop(
    stop: asyncio.Event, every: float, enabled: bool = True
) -> None:
    # Queues due discovery and refresh runs for every org, now and then every
    # `every` seconds. Duplicates are impossible: due counts recent runs, and
    # the active-run index sees runs other workers or the CLI cron queued.
    if not enabled:
        logger.info("Scheduled runs are off (SCHEDULES_ENABLED=false)")
        return
    if every <= 0:
        logger.info("Schedule checks are off")
        return
    while not stop.is_set():
        try:
            async with open_conn() as conn:
                counts = await cron.queue_due(conn)
            if any(c["queued"] for c in counts.values()):
                logger.info("Schedule check: %s", cron.describe(counts))
        except Exception:
            logger.error("Schedule check failed", exc_info=True)
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), every)


async def stop_loop(stop: asyncio.Event, every: float) -> None:
    # Applies the follow-up stop rules to every open task in this worker's
    # orgs, so an exclusion added, a role closed by refresh or a stage change
    # stops follow-ups within `every` seconds.
    if every <= 0:
        logger.info("Follow-up stop checks are off")
        return
    while not stop.is_set():
        try:
            async with open_conn() as conn:
                stopped = await stops.sweep(conn, mode_org_ids())
            if stopped:
                logger.info(
                    "Stop check: follow-ups stopped on %s opportunities", stopped
                )
        except Exception:
            logger.error("Stop check failed", exc_info=True)
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), every)


async def main() -> None:
    settings = get_settings()
    setup_logging(settings)
    setup_tracing(settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    beats = asyncio.create_task(
        heartbeat(worker_name(), stop, settings.worker_heartbeat_seconds)
    )
    schedules = asyncio.create_task(
        schedule_loop(stop, settings.schedule_check_seconds, settings.schedules_enabled)
    )
    stop_checks = asyncio.create_task(stop_loop(stop, settings.stop_check_seconds))
    logger.info("Worker started")
    # A run in progress finishes before the worker stops.
    while not stop.is_set():
        try:
            run = await claim()
            if run is not None:
                await process_run(run)
                continue
        except Exception:
            logger.error("Worker loop error", exc_info=True)
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), settings.worker_poll_seconds)
    await beats
    await schedules
    await stop_checks
    await close_http_client()
    await get_engine().dispose()
    shutdown_tracing()
    logger.info("Worker stopped")


if __name__ == "__main__":
    asyncio.run(main())
