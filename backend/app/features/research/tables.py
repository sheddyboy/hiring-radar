from sqlalchemy import (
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

# Research notes from one Exa Agent run about a company. Notes, never company
# facts: nothing here fills the company's fields. `notes` holds the checked
# structured output (each list item with its source URL); `sources` the
# grounding citations Exa gave, blocked sites removed. People appear only by
# role: never names or contact details.
company_research = Table(
    "company_research",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False),
    Column(
        "company_id",
        Uuid,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("project_id", Uuid, ForeignKey("projects.id", ondelete="SET NULL")),
    Column("run_id", Uuid, ForeignKey("runs.id", ondelete="SET NULL")),
    Column("effort", Text, nullable=False),
    Column("summary", Text, nullable=False),
    Column("notes", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("sources", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("cost_dollars", Numeric(10, 4), nullable=False, server_default="0"),
    Column("cost_source", Text, nullable=False, server_default="estimate"),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Index("ix_company_research_org_company", "org_id", "company_id", "created_at"),
)
