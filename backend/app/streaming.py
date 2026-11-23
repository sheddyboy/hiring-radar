import json
from typing import Any
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.runs.tables import run_events

KEEPALIVE = ": keepalive\n\n"


async def emit_event(
    conn: AsyncConnection,
    org_id: UUID,
    run_id: UUID,
    kind: str,
    message: str,
    data: dict[str, Any] | None = None,
) -> None:
    # Handlers get an autocommit connection, so each event is visible to SSE at once.
    stmt = insert(run_events).values(
        org_id=org_id,
        run_id=run_id,
        kind=kind,
        message=message,
        data=jsonable_encoder(data or {}),
    )
    await conn.execute(stmt)


def format_sse(event: dict[str, Any]) -> str:
    # The run_events id is the SSE id, so clients resume with Last-Event-ID.
    body = {
        "message": event["message"],
        "data": event["data"],
        "created_at": event["created_at"],
    }
    payload = json.dumps(jsonable_encoder(body))
    return f"id: {event['id']}\nevent: {event['kind']}\ndata: {payload}\n\n"
