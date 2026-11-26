"""The 'reply_classify' run: one fast-model call per pasted reply.

payload {"reply_id": ...}. The model gives the class, a confidence, a reason
and a next step (plus a return date or a referral role); checks.py rejects
anything unusable, which leaves the reply for the consultant to classify.
A usable class is applied at once (apply.py). The reply text goes to the
LLM and Phoenix only, never to logs.
"""

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.contacts.access import org_people_allowed
from app.features.opportunities import queries as opportunity_queries
from app.features.outreach import queries as outreach_queries
from app.features.outreach.facts import when
from app.features.replies import prompts, queries
from app.features.replies.apply import apply_class
from app.features.replies.checks import checked_class
from app.features.replies.shapes import ReplyClass
from app.integrations.llm import call_llm
from app.streaming import emit_event
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)

USAGE = ("llm_calls", "input_tokens", "output_tokens")


def payload_reply(payload: dict[str, Any]) -> UUID:
    try:
        return UUID(str(payload["reply_id"]))
    except (KeyError, ValueError):
        raise ValueError("reply_id must be a UUID") from None


async def last_sent(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID
) -> dict | None:
    sent = [
        m
        for m in await outreach_queries.opportunity_messages(
            conn, org_id, opportunity_id
        )
        if m["status"] == "sent"
    ]
    if not sent:
        return None
    m = max(sent, key=lambda m: m["sent_at"])
    return {"subject": m["subject"], "sent_on": when(m["sent_at"])}


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    org_id, run_id = run["org_id"], run["id"]
    if not await org_people_allowed(conn, org_id):
        raise ValueError("Replies are only available in a demo org")
    reply = await queries.get_reply(conn, org_id, payload_reply(run["payload"]))
    if reply is None:
        # Deleted before the run started: nothing to do.
        return dict.fromkeys(USAGE, 0) | {"outcome": "deleted"}
    o = await opportunity_queries.get_opportunity(conn, org_id, reply["opportunity_id"])
    if o is None or o["project_id"] != run["project_id"]:
        raise ValueError("Opportunity not found in this project")
    stats: dict[str, Any] = dict.fromkeys(USAGE, 0)
    if reply["class"] is not None:
        return stats | {"outcome": "already_classified"}
    label = f"{o['company_name']}: reply"
    with chain_span("reply_classify.reply", label) as span:
        span.set_attribute("opportunity.id", str(o["id"]))
        span.set_attribute("reply.id", str(reply["id"]))
        messages = prompts.reply_classify(
            o,
            await last_sent(conn, org_id, o["id"]),
            reply["body"],
            reply["received_on"].isoformat(),
        )
        answer, usage = await call_llm("reply_classify", "fast", ReplyClass, messages)
        for key in USAGE:
            stats[key] += usage.get(key, 0)
        values = checked_class(answer, reply["received_on"]) if answer else None
        if values is None:
            outcome = "llm_no_reply" if answer is None else "dropped"
            set_json_output(span, {"outcome": outcome})
            await queries.update_reply(conn, org_id, reply["id"], {"run_id": run_id})
            return stats | {"outcome": outcome}
        set_json_output(
            span,
            {
                "outcome": "classified",
                "class": values["class"],
                "confidence": values["confidence"],
            },
        )
    # The cause goes on the timeline before its effects.
    await opportunity_queries.add_event(
        conn,
        org_id,
        o["id"],
        "reply_classified",
        {"reply_id": str(reply["id"]), "class": values["class"], "source": "llm"},
        None,
    )
    await apply_class(conn, org_id, reply, values | {"run_id": run_id}, "llm", None)
    await emit_event(conn, org_id, run_id, "progress", f"{label}: {values['class']}")
    return stats | {"outcome": "classified", "class": values["class"]}
