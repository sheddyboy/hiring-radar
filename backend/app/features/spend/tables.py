from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Table,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.db import metadata

KINDS = (
    "webset",
    "webset_search",
    "import",
    "enrich_webset",
    "search",
    "preview",
    "agent",
)
# `estimate` until Exa reports what the call cost, so spend never counts a
# running or crashed call as free.
COST_SOURCES = ("exa", "estimate")

# One Exa call (or a run's batch of searches) and what it cost. A webset
# search's row is written as soon as Exa returns its id, so a rerun of the
# same run can resume that search instead of paying for a new one.
exa_calls = Table(
    "exa_calls",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False),
    Column("project_id", Uuid, ForeignKey("projects.id", ondelete="SET NULL")),
    Column("run_id", Uuid, ForeignKey("runs.id", ondelete="SET NULL")),
    Column("kind", Text, nullable=False),
    Column("exa_id", Text),
    Column("status", Text, nullable=False),
    Column("cost_dollars", Numeric(10, 4), nullable=False, server_default="0"),
    Column("cost_source", Text, nullable=False, server_default="estimate"),
    # Counts behind the cost: items, analyzed, searches, enrichments, an
    # import's content hash. Never page text or contact details.
    Column("units", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("dashboard_url", Text),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Column("finished_at", DateTime(timezone=True)),
    CheckConstraint(
        "kind IN (" + ", ".join(f"'{k}'" for k in KINDS) + ")", name="kind"
    ),
    CheckConstraint(
        "cost_source IN (" + ", ".join(f"'{s}'" for s in COST_SOURCES) + ")",
        name="cost_source",
    ),
    Index("ix_exa_calls_org_created", "org_id", "created_at"),
    Index("ix_exa_calls_run", "run_id"),
)
