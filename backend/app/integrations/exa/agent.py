"""Exa Agent API: one research run, polled until it ends.

An Agent run searches and reads the web for a minute or two, then returns
text, output shaped by our JSON schema, and grounding citations per field.
wait_for_run() records each poll as an event on one exa.agent.wait span, as
discovery's search wait does.
"""

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app.config import get_settings
from app.integrations.exa.client import cost_of, exa_request
from app.tracing import set_json_output, tool_span

RUNS = "/agent/runs"
DONE = {"completed", "failed", "cancelled"}

# Exa's fixed price per run by effort (exa.ai/docs, 22 Nov 2026), our estimate
# until a run reports costDollars. auto and ultra are metered, so not allowed.
EFFORT_PRICES = {
    "minimal": 0.012,
    "low": 0.025,
    "medium": 0.10,
    "high": 0.50,
    "xhigh": 1.00,
}


async def create_run(body: dict[str, Any]) -> dict[str, Any]:
    return await exa_request(
        "POST",
        RUNS,
        "exa.agent.create",
        body=body,
        input_value=json.dumps({"query": body["query"], "effort": body.get("effort")}),
        attributes={"exa.effort": str(body.get("effort") or "")},
    )


async def get_run(run_id: str, traced: bool = True) -> dict[str, Any]:
    return await exa_request(
        "GET", f"{RUNS}/{run_id}", "exa.agent.get" if traced else None
    )


async def cancel_run(run_id: str) -> dict[str, Any]:
    return await exa_request("POST", f"{RUNS}/{run_id}/cancel", "exa.agent.cancel")


async def wait_for_run(
    run_id: str,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> tuple[dict[str, Any], bool]:
    # Returns the final run and whether it timed out (then it is cancelled
    # and the returned run is the cancelled one, with no output).
    settings = get_settings()
    started = time.monotonic()
    with tool_span("exa.agent.wait", run_id) as span:
        span.set_attribute("exa.id", run_id)
        while True:
            run = await get_run(run_id, traced=False)
            span.add_event("poll", {"status": str(run.get("status"))})
            if run.get("status") in DONE:
                timed_out = False
                break
            if time.monotonic() - started > settings.exa_max_wait_seconds:
                span.add_event("stop", {"reason": "timeout"})
                run = await cancel_run(run_id)
                timed_out = True
                break
            await sleep(settings.exa_poll_seconds)
        span.set_attribute("exa.status", str(run.get("status")))
        cost = cost_of(run)
        if cost is not None:
            span.set_attribute("exa.cost_dollars", cost)
        set_json_output(
            span,
            {
                "status": run.get("status"),
                "stop_reason": run.get("stopReason"),
                "cost_dollars": cost,
                "timed_out": timed_out,
            },
        )
    return run, timed_out
