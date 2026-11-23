from typing import Any
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Table,
    Text,
    Uuid,
    func,
    insert,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection

from app.db import metadata

# One row per user change, shared by every feature.
audit_log = Table(
    "audit_log",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column("actor_id", Uuid, ForeignKey("profiles.id"), nullable=True),
    Column("entity", Text, nullable=False),
    Column("entity_id", Uuid, nullable=False),
    Column("action", Text, nullable=False),
    Column("before", JSONB, nullable=True),
    Column("after", JSONB, nullable=True),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Index("ix_audit_log_entity", "entity", "entity_id"),
)


async def write_audit(
    conn: AsyncConnection,
    org_id: UUID,
    actor_id: UUID | None,
    entity: str,
    entity_id: UUID,
    action: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    # jsonable_encoder turns UUIDs and datetimes into JSON-safe values.
    stmt = insert(audit_log).values(
        org_id=org_id,
        actor_id=actor_id,
        entity=entity,
        entity_id=entity_id,
        action=action,
        before=jsonable_encoder(before),
        after=jsonable_encoder(after),
    )
    await conn.execute(stmt)


async def write_audits(
    conn: AsyncConnection,
    org_id: UUID,
    actor_id: UUID | None,
    entity: str,
    action: str,
    changes: list[tuple[UUID, dict[str, Any]]],
) -> None:
    # Many 'after'-only rows in one insert, for bulk actions.
    if not changes:
        return
    rows = [
        {
            "org_id": org_id,
            "actor_id": actor_id,
            "entity": entity,
            "entity_id": entity_id,
            "action": action,
            "after": jsonable_encoder(after),
        }
        for entity_id, after in changes
    ]
    await conn.execute(insert(audit_log).values(rows))
