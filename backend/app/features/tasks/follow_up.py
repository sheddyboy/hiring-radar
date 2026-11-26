"""The 'follow_up_draft' run: a follow-up email for a due task.

payload {"task_id": ...}. Reuses the first email's facts (outreach/facts.py,
via outreach/draft.gather) plus one fact per earlier email (when it was sent
and its subject); the earlier emails' text goes in as context only. The same
checks as the first email; the subject is "Re: <first subject>" so it threads.
Saved as the task's `follow_up` email and approved like any other. The stop
rules run first: a stopped task is never drafted. Text goes to the LLM and
Phoenix, never to logs.
"""

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.contacts.access import org_people_allowed
from app.features.opportunities import queries as opportunity_queries
from app.features.outreach import checks
from app.features.outreach import queries as outreach_queries
from app.features.outreach.draft import USAGE, gather
from app.features.outreach.facts import when
from app.features.outreach.shapes import OutreachDraft
from app.features.tasks import prompts, queries, stops
from app.integrations.llm import call_llm
from app.streaming import emit_event
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)


def payload_task(payload: dict[str, Any]) -> UUID:
    try:
        return UUID(str(payload["task_id"]))
    except (KeyError, ValueError):
        raise ValueError("task_id must be a UUID") from None


def re_subject(subject: str) -> str:
    return subject if subject.lower().startswith("re:") else f"Re: {subject}"


def earlier_facts(
    facts: list[dict[str, str]], sent: list[dict[str, Any]]
) -> list[dict[str, str]]:
    # One fact per earlier email, numbered after the others.
    extra = []
    for n, m in enumerate(sent, len(facts) + 1):
        label = "First email" if m["kind"] == "first_touch" else "Follow-up"
        text = f'{label} sent {when(m["sent_at"])}, subject "{m["subject"]}"'
        extra.append({"id": f"F{n}", "kind": "earlier_email", "text": text})
    return facts + extra


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    org_id, run_id = run["org_id"], run["id"]
    if not await org_people_allowed(conn, org_id):
        raise ValueError("Outreach is only available in a demo org")
    task = await queries.get_task(conn, org_id, payload_task(run["payload"]))
    if task is None or task["kind"] != "email":
        raise ValueError("Follow-up task not found")
    o = await opportunity_queries.get_opportunity(conn, org_id, task["opportunity_id"])
    if o is None or o["project_id"] != run["project_id"]:
        raise ValueError("Opportunity not found in this project")
    stats: dict[str, Any] = dict.fromkeys(USAGE, 0)
    if task["status"] != "open":
        return stats | {"outcome": f"task_{task['status']}"}
    reason = await stops.apply_stops(conn, org_id, o)
    if reason:
        return stats | {"outcome": "stopped", "reason": reason[0]}
    sent = [
        m
        for m in await outreach_queries.opportunity_messages(conn, org_id, o["id"])
        if m["status"] == "sent"
    ]
    first = next((m for m in sent if m["kind"] == "first_touch"), None)
    if first is None:
        raise ValueError("The first email has not been sent")
    facts, candidate_id, contact_id = await gather(
        conn, org_id, o, run.get("created_by")
    )
    facts = earlier_facts(facts, sent)
    earlier = [{"sent_on": when(m["sent_at"]), "body": m["body"]} for m in sent]
    stats["facts"] = len(facts)
    step = task["step"]
    label = f"{o['company_name']}: follow-up {step}"
    with chain_span("follow_up_draft.task", label) as span:
        span.set_attribute("opportunity.id", str(o["id"]))
        span.set_attribute("task.step", step)
        span.set_attribute("outreach.facts", len(facts))
        reply, usage = await call_llm(
            "follow_up_draft",
            "smart",
            OutreachDraft,
            prompts.follow_up_draft(o, facts, step, earlier),
        )
        for key in USAGE:
            stats[key] += usage.get(key, 0)
        subject = re_subject(first["subject"])
        if reply is None or not checks.usable(subject, reply.body):
            outcome = "llm_no_reply" if reply is None else "dropped"
            set_json_output(span, {"outcome": outcome})
            return stats | {"outcome": outcome}
        claims = [c.model_dump() for c in reply.claims]
        flags = checks.all_flags(subject, reply.body, facts, claims)
        set_json_output(
            span, {"outcome": "drafted", "flags": flags, "claims": len(claims)}
        )
    saved = await outreach_queries.save_follow_up(
        conn,
        org_id,
        o["id"],
        task["id"],
        {
            "subject": subject,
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
        return stats | {"outcome": "already_submitted"}
    await opportunity_queries.add_event(
        conn,
        org_id,
        o["id"],
        "draft_created",
        {"flags": len(flags), "step": step, "candidate_id": str(candidate_id)},
        None,
    )
    word = "flag" if len(flags) == 1 else "flags"
    await emit_event(
        conn, org_id, run_id, "progress", f"{label}: draft ready, {len(flags)} {word}"
    )
    logger.info("Follow-up %s drafted for %s with %s flags", step, o["id"], len(flags))
    return stats | {"outcome": "drafted", "flags": len(flags), "step": step}
