"""The 'outreach_draft' run: a first email to the hiring manager, led by the
opportunity's picked candidate.

payload {"opportunity_id": ...}. Builds the numbered facts from what we store
(facts.py), asks the smart model for a subject, body and the facts each claim
rests on, then runs the checks (checks.py). Flags are saved with the draft for
the consultant; they never stop it being saved. Replaces the opportunity's
unsent draft. Subject and body go to the LLM and Phoenix, never to logs.
"""

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.accounts.queries import get_profile
from app.features.candidates import queries as candidate_queries
from app.features.contacts import queries as contact_queries
from app.features.contacts.access import org_people_allowed
from app.features.contacts.blocking import blocked_reason
from app.features.opportunities import queries as opportunity_queries
from app.features.outreach import checks, prompts, queries
from app.features.outreach.facts import build_facts
from app.features.outreach.shapes import OutreachDraft
from app.features.signals import queries as signal_queries
from app.integrations.llm import call_llm
from app.streaming import emit_event
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)

USAGE = ("llm_calls", "input_tokens", "output_tokens")
NO_CANDIDATE = "Pick a candidate to lead with first"


def payload_opportunity(payload: dict[str, Any]) -> UUID:
    try:
        return UUID(str(payload["opportunity_id"]))
    except (KeyError, ValueError):
        raise ValueError("opportunity_id must be a UUID") from None


async def sender_of(conn: AsyncConnection, actor_id: UUID | None) -> dict[str, str]:
    # Who signs the email: the consultant who asked for it, at their firm.
    profile = await get_profile(conn, actor_id) if actor_id else None
    if profile is None:
        return {"name": "The team", "firm": "our firm"}
    return {"name": profile["full_name"], "firm": profile["org_name"]}


async def gather(
    conn: AsyncConnection, org_id: UUID, o: dict[str, Any], actor_id: UUID | None
) -> tuple[list[dict[str, str]], UUID, UUID | None]:
    # (facts, candidate_id, contact_id). Raises when no candidate is picked.
    pick = await candidate_queries.get_pick(conn, org_id, o["id"])
    if pick is None:
        raise ValueError(NO_CANDIDATE)
    candidate = await candidate_queries.get_candidate(
        conn, org_id, pick["candidate_id"]
    )
    contact = None
    if o.get("contact_id"):
        contact = await contact_queries.get_contact(conn, org_id, o["contact_id"])
    signals = await signal_queries.recent_signals(conn, org_id, [o["company_id"]])
    facts = build_facts(
        o,
        signals.get(o["company_id"], []),
        candidate,
        contact,
        await sender_of(conn, actor_id),
    )
    return facts, pick["candidate_id"], contact["id"] if contact else None


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    org_id, run_id = run["org_id"], run["id"]
    if not await org_people_allowed(conn, org_id):
        raise ValueError("Outreach is only available in a demo org")
    opportunity_id = payload_opportunity(run["payload"])
    o = await opportunity_queries.get_opportunity(conn, org_id, opportunity_id)
    if o is None or o["project_id"] != run["project_id"]:
        raise ValueError("Opportunity not found in this project")
    reason = await blocked_reason(conn, org_id, o["company_domain"], o["company_name"])
    if reason:
        raise ValueError(reason)
    facts, candidate_id, contact_id = await gather(
        conn, org_id, o, run.get("created_by")
    )
    stats: dict[str, Any] = dict.fromkeys(USAGE, 0) | {"facts": len(facts)}
    label = f"{o['company_name']}: {o.get('vacancy_title') or 'news lead'}"
    with chain_span("outreach_draft.opportunity", label) as span:
        span.set_attribute("opportunity.id", str(opportunity_id))
        span.set_attribute("outreach.facts", len(facts))
        reply, usage = await call_llm(
            "outreach_draft", "smart", OutreachDraft, prompts.outreach_draft(o, facts)
        )
        for key in USAGE:
            stats[key] += usage.get(key, 0)
        if reply is None or not checks.usable(reply.subject, reply.body):
            outcome = "llm_no_reply" if reply is None else "dropped"
            set_json_output(span, {"outcome": outcome})
            return stats | {"outcome": outcome}
        claims = [c.model_dump() for c in reply.claims]
        flags = checks.all_flags(reply.subject, reply.body, facts, claims)
        set_json_output(
            span, {"outcome": "drafted", "flags": flags, "claims": len(claims)}
        )
    saved = await queries.save_draft(
        conn,
        org_id,
        opportunity_id,
        {
            "subject": reply.subject.strip(),
            "body": reply.body.strip(),
            "facts": facts,
            "flags": flags,
            "contact_id": contact_id,
            "candidate_id": candidate_id,
            "run_id": run_id,
            "created_by": run.get("created_by"),
        },
    )
    if saved is None:
        # Submitted for approval while this run was writing: keep that one.
        return stats | {"outcome": "already_submitted"}
    await opportunity_queries.add_event(
        conn,
        org_id,
        opportunity_id,
        "draft_created",
        {"flags": len(flags), "candidate_id": str(candidate_id)},
        None,
    )
    word = "flag" if len(flags) == 1 else "flags"
    await emit_event(
        conn, org_id, run_id, "progress", f"{label}: draft ready, {len(flags)} {word}"
    )
    logger.info(
        "Draft saved for opportunity %s with %s flags", opportunity_id, len(flags)
    )
    return stats | {"outcome": "drafted", "flags": len(flags)}
