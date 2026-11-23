from typing import Any

from langchain_core.messages import HumanMessage
from sqlalchemy.ext.asyncio import AsyncConnection

from app.integrations.llm import get_llm
from app.streaming import emit_event

PROMPT = "In one sentence, what does an executive search firm do?"


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    # Smoke test for the LLM and Phoenix: one traced call, session_id = run_id.
    reply = await get_llm("fast").ainvoke([HumanMessage(PROMPT)])
    # The reply text goes to Phoenix, not to events or logs.
    await emit_event(
        conn,
        run["org_id"],
        run["id"],
        "progress",
        "LLM replied",
        {"reply_chars": len(str(reply.content))},
    )
    return {"llm_calls": 1}
