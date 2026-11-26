from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    Table,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.db import metadata
from app.features.companies.tables import timestamp

# Anonymised candidate profiles that outreach leads with (slice 30). Behind
# the people switch: only a demo org with people features on stores them,
# since an anonymised profile of a real person can still identify them. No
# name, contact, employer or link fields, and free text is checked for them.
candidates = Table(
    "candidates",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column("headline", Text, nullable=False),
    Column("current_title", Text, nullable=False),
    Column("seniority", Text, nullable=False),
    Column("sectors", ARRAY(Text), nullable=False, server_default=text("'{}'")),
    Column("locations", ARRAY(Text), nullable=False, server_default=text("'{}'")),
    Column("summary", Text, nullable=False, server_default=""),
    Column("achievements", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("availability", Text, nullable=False, server_default="open_to_offers"),
    Column("status", Text, nullable=False, server_default="active"),
    Column("created_by", Uuid, ForeignKey("profiles.id")),
    timestamp("created_at"),
    timestamp("updated_at"),
    CheckConstraint(
        "seniority IN ('junior', 'mid', 'senior', 'director', 'vp', 'executive')",
        name="seniority",
    ),
    CheckConstraint(
        "availability IN ('available', 'open_to_offers', 'not_looking')",
        name="availability",
    ),
    CheckConstraint("status IN ('active', 'archived')", name="status"),
)

# The candidate an opportunity's outreach leads with: one per opportunity,
# picked by the candidate_match run or chosen by a consultant.
opportunity_candidates = Table(
    "opportunity_candidates",
    metadata,
    Column(
        "opportunity_id",
        Uuid,
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column(
        "candidate_id",
        Uuid,
        ForeignKey("candidates.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("score", Integer),
    Column("reasons", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("source", Text, nullable=False),
    Column("run_id", Uuid, ForeignKey("runs.id", ondelete="SET NULL")),
    timestamp("created_at"),
    timestamp("updated_at"),
    CheckConstraint("source IN ('llm', 'consultant')", name="source"),
    CheckConstraint("score IS NULL OR score BETWEEN 0 AND 100", name="score"),
    Index("ix_opportunity_candidates_candidate_id", "candidate_id"),
)
