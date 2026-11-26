"""The 'hiring_manager' run: name the likely hiring manager of each new
opportunity in a project, as a job title with a reason, never a person.

Picks up every open opportunity with no role yet (none a consultant set), at
most MAX_PER_RUN, and reads the list again when done, so ones pursued while it
ran are not missed. One fast LLM call each. A reply that is empty, holds an
email or link, or names a role longer than a job title is dropped and the
opportunity stays blank for the next run.
"""

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.opportunities import checks, prompts, queries
from app.features.opportunities.shapes import HiringManagerGuess
from app.features.projects import queries as project_queries
from app.integrations.llm import call_llm
from app.streaming import emit_event
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)

MAX_PER_RUN = 20
USAGE = ("llm_calls", "input_tokens", "output_tokens")
STATS = ("opportunities", "filled", "dropped", "llm_no_reply", "changed_meanwhile")


def label(o: dict[str, Any]) -> str:
    what = o.get("vacancy_title") or f"{o.get('signal_kind')} news"
    return f"{o['company_name']}: {what}"


async def guess_one(
    conn: AsyncConnection, run: dict[str, Any], o: dict[str, Any], stats: dict
) -> None:
    org_id = run["org_id"]
    with chain_span("hiring_manager.opportunity", label(o)) as span:
        span.set_attribute("opportunity.id", str(o["id"]))
        messages = prompts.hiring_manager(o)
        reply, usage = await call_llm(
            "hiring_manager", "fast", HiringManagerGuess, messages
        )
        for key in USAGE:
            stats[key] += usage.get(key, 0)
        if reply is None:
            stats["llm_no_reply"] += 1
            set_json_output(span, {"outcome": "llm_no_reply"})
            return
        values = checks.checked_guess(reply.role, reply.reason, reply.alternatives)
        if values is None:
            stats["dropped"] += 1
            set_json_output(span, {"outcome": "dropped"})
            return
        values["hiring_manager_confidence"] = reply.confidence
        if not await queries.set_guess(conn, org_id, o["id"], values):
            # A consultant set the role, or it was pursued then closed.
            stats["changed_meanwhile"] += 1
            set_json_output(span, {"outcome": "changed_meanwhile"})
            return
        event = {
            "role": values["hiring_manager_role"],
            "confidence": reply.confidence,
            "reason": values["hiring_manager_reason"],
            "alternatives": values["hiring_manager_alternatives"],
        }
        await queries.add_event(
            conn, org_id, o["id"], "hiring_manager_set", event, None
        )
        stats["filled"] += 1
        set_json_output(span, {"outcome": "filled"} | event)
    await emit_event(
        conn,
        org_id,
        run["id"],
        "progress",
        f"{label(o)}: likely hiring manager {event['role']} ({reply.confidence})",
        {"opportunity_id": str(o["id"]), "role": event["role"]},
    )


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    org_id, project_id = run["org_id"], run["project_id"]
    if await project_queries.get_project(conn, org_id, project_id) is None:
        raise ValueError("Project not found")
    stats: dict[str, Any] = dict.fromkeys(STATS + USAGE, 0)
    tried: set[UUID] = set()
    while stats["opportunities"] < MAX_PER_RUN:
        left = MAX_PER_RUN - stats["opportunities"]
        pending = await queries.list_pending(conn, org_id, project_id, MAX_PER_RUN)
        todo = [o for o in pending if o["id"] not in tried][:left]
        if not todo:
            break
        for o in todo:
            tried.add(o["id"])
            stats["opportunities"] += 1
            await guess_one(conn, run, o, stats)
    logger.info(
        "Hiring manager: %s filled of %s", stats["filled"], stats["opportunities"]
    )
    return stats
