from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)

from app.db import metadata

KINDS = (
    "funding",
    "expansion",
    "leadership_hire",
    "acquisition",
    "product_launch",
    "headcount_growth",
    "restructuring",
    "other",
)

# Dated hiring signals read from news about a company, each backed by an article.
company_signals = Table(
    "company_signals",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column(
        "company_id",
        Uuid,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("kind", Text, nullable=False),
    Column("summary", Text, nullable=False),
    Column("published_at", DateTime(timezone=True), nullable=False),
    Column("source_url", Text, nullable=False),
    Column("evidence_id", Uuid, ForeignKey("evidence.id", ondelete="SET NULL")),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    CheckConstraint(
        "kind IN (" + ", ".join(f"'{k}'" for k in KINDS) + ")", name="kind"
    ),
    # One article can hold two signals (a round and a new office), never one twice.
    UniqueConstraint("company_id", "kind", "source_url"),
    Index(
        "ix_company_signals_company_published", "company_id", text("published_at DESC")
    ),
)
