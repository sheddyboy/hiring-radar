"""The 'candidate_match' run: pick the candidate an opportunity's outreach
leads with, with reasons.

payload {"opportunity_id": ...}. Rules shortlist the active pool
(ranking.py), then one smart LLM call picks from it. The reply must name a key
it was shown and give at least one reason with no contact details, or nothing
is saved. A consultant's choice is never replaced. Profile text goes to the
LLM and Phoenix, never to logs.
"""

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.candidates import prompts, queries, ranking
from app.features.candidates.checks import MAX_ITEM, clean, has_contact_details
from app.features.candidates.shapes import CandidatePick
from app.features.contacts.access import org_people_allowed
from app.features.opportunities import queries as opportunity_queries
from app.features.projects import queries as project_queries
from app.integrations.llm import call_llm
from app.streaming import emit_event
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)

USAGE = ("llm_calls", "input_tokens", "output_tokens")
MAX_REASONS = 3


def payload_opportunity(payload: dict[str, Any]) -> UUID:
    try:
        return UUID(str(payload["opportunity_id"]))
    except (KeyError, ValueError):
        raise ValueError("opportunity_id must be a UUID") from None


def checked_reasons(reasons: list[str]) -> list[str]:
    # Short, contact-free reasons; at most three.
    kept = []
    for reason in reasons:
        reason = clean(reason)
        if reason and len(reason) <= MAX_ITEM and not has_contact_details(reason):
            kept.append(reason)
    return kept[:MAX_REASONS]


def checked_pick(reply: CandidatePick, keys: dict[str, dict]) -> dict | None:
    # Column values for a usable reply, else None.
    candidate = keys.get(reply.candidate.strip().upper())
    reasons = checked_reasons(reply.reasons)
    if candidate is None or not reasons:
        return None
    return {
        "candidate_id": candidate["id"],
        "score": max(0, min(100, reply.score)),
        "reasons": reasons,
        "source": "llm",
    }


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    org_id, run_id = run["org_id"], run["id"]
    if not await org_people_allowed(conn, org_id):
        raise ValueError("Candidates are only available in a demo org")
    opportunity_id = payload_opportunity(run["payload"])
    o = await opportunity_queries.get_opportunity(conn, org_id, opportunity_id)
    if o is None or o["project_id"] != run["project_id"]:
        raise ValueError("Opportunity not found in this project")
    stats: dict[str, Any] = dict.fromkeys(("shortlisted", *USAGE), 0)
    existing = await queries.get_pick(conn, org_id, opportunity_id)
    if existing and existing["source"] == "consultant":
        return stats | {"outcome": "kept_consultant"}
    project = await project_queries.get_project(conn, org_id, o["project_id"])
    sectors = (project or {}).get("criteria", {}).get("sectors", [])
    pool = await queries.list_candidates(conn, org_id)
    shortlist = ranking.shortlist(pool, ranking.target_of(o, sectors))
    stats["shortlisted"] = len(shortlist)
    if not shortlist:
        await emit_event(conn, org_id, run_id, "progress", "No active candidates")
        return stats | {"outcome": "no_candidates"}
    keys = {f"C{n}": c for n, c in enumerate(shortlist, start=1)}
    label = f"{o['company_name']}: {o.get('vacancy_title') or 'news lead'}"
    with chain_span("candidate_match.opportunity", label) as span:
        span.set_attribute("opportunity.id", str(opportunity_id))
        span.set_attribute("candidates.shortlisted", len(shortlist))
        reply, usage = await call_llm(
            "candidate_match",
            "smart",
            CandidatePick,
            prompts.candidate_match(o, shortlist),
        )
        for key in USAGE:
            stats[key] += usage.get(key, 0)
        values = checked_pick(reply, keys) if reply else None
        outcome = (
            "llm_no_reply" if reply is None else "dropped" if values is None else ""
        )
        if values is not None:
            values["run_id"] = run_id
            saved = await queries.save_pick(
                conn, org_id, opportunity_id, values, over_consultant=False
            )
            outcome = "picked" if saved else "kept_consultant"
        set_json_output(
            span, {"outcome": outcome, "key": reply.candidate if reply else None}
        )
    if outcome != "picked":
        return stats | {"outcome": outcome}
    chosen = next(c for c in shortlist if c["id"] == values["candidate_id"])
    event = {
        "candidate_id": str(chosen["id"]),
        "headline": chosen["headline"],
        "score": values["score"],
    }
    await opportunity_queries.add_event(
        conn, org_id, opportunity_id, "candidate_picked", event, None
    )
    await emit_event(
        conn,
        org_id,
        run_id,
        "progress",
        f'{label}: lead with "{chosen["headline"]}" ({values["score"]})',
        {"candidate_id": str(chosen["id"])},
    )
    logger.info("Candidate picked for opportunity %s", opportunity_id)
    return stats | {"outcome": "picked", "score": values["score"]}
