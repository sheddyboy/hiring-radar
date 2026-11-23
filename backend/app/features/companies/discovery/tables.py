from sqlalchemy import Column, DateTime, ForeignKey, Index, Table, Uuid, func, text
from sqlalchemy.dialects.postgresql import JSONB

from app.db import metadata

# The plan a discovery preview compiled, so a run started from that preview
# sends Exa exactly the criteria the consultant checked. `criteria` is the
# project's company criteria at preview time: a run uses the plan only while
# they are unchanged. Holds criteria and plan text only, no contact details.
discovery_previews = Table(
    "discovery_previews",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False),
    Column(
        "project_id",
        Uuid,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("created_by", Uuid, ForeignKey("profiles.id", ondelete="SET NULL")),
    Column("criteria", JSONB, nullable=False),
    Column("plan", JSONB, nullable=False),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Index("ix_discovery_previews_org_project", "org_id", "project_id"),
)
