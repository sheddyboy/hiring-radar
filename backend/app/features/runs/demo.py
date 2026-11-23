import asyncio
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from app.streaming import emit_event

STEPS = 3
STEP_SECONDS = 1.0


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    # Dummy handler that proves the queue, worker and SSE stream end to end.
    for step in range(1, STEPS + 1):
        await asyncio.sleep(STEP_SECONDS)
        await emit_event(
            conn,
            run["org_id"],
            run["id"],
            "progress",
            f"Step {step} of {STEPS}",
            {"step": step, "total": STEPS},
        )
    return {"steps": STEPS}
