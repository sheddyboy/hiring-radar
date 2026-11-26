from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Table,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.db import metadata
from app.features.companies.tables import timestamp

# A project pursuing a company, through one vacancy or one signal (slice 28).
# The hiring manager is a role ("CEO"), never a person: no names or contact
# details live here. Later stages attach to the opportunity.
opportunities = Table(
    "opportunities",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column(
        "project_id",
        Uuid,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "company_id",
        Uuid,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("vacancy_id", Uuid, ForeignKey("vacancies.id", ondelete="SET NULL")),
    Column("signal_id", Uuid, ForeignKey("company_signals.id", ondelete="SET NULL")),
    Column("stage", Text, nullable=False, server_default="open"),
    Column("hiring_manager_role", Text),
    Column("hiring_manager_reason", Text),
    Column("hiring_manager_confidence", Text),
    Column(
        "hiring_manager_alternatives",
        JSONB,
        nullable=False,
        server_default=text("'[]'::jsonb"),
    ),
    Column("hiring_manager_source", Text),
    # The person holding the role, when people features are on (slice 29).
    Column("contact_id", Uuid, ForeignKey("contacts.id", ondelete="SET NULL")),
    # Marked by hand until slice 34 reads replies; the stop rules read it.
    Column("replied_at", DateTime(timezone=True)),
    Column("replied_by", Uuid, ForeignKey("profiles.id")),
    Column("created_by", Uuid, ForeignKey("profiles.id")),
    timestamp("created_at"),
    timestamp("updated_at"),
    # Slice 34 widens the stages: contacted when the first email is sent, then
    # what a classified reply says (engaged, meeting, nurture, lost).
    CheckConstraint(
        "stage IN ('open', 'contacted', 'engaged', 'meeting', 'nurture', 'won', "
        "'lost')",
        name="stage",
    ),
    CheckConstraint(
        "hiring_manager_confidence IN ('high', 'medium', 'low')",
        name="hiring_manager_confidence",
    ),
    CheckConstraint(
        "hiring_manager_source IN ('llm', 'consultant')", name="hiring_manager_source"
    ),
    Index(
        "uq_opportunities_project_vacancy",
        "project_id",
        "vacancy_id",
        unique=True,
        postgresql_where=text("vacancy_id IS NOT NULL"),
    ),
    Index(
        "uq_opportunities_project_signal",
        "project_id",
        "signal_id",
        unique=True,
        postgresql_where=text("signal_id IS NOT NULL"),
    ),
    Index("ix_opportunities_project_created_at", "project_id", "created_at"),
)

# Timeline of an opportunity. `kind` has no CHECK, like run_events, so later
# slices add kinds (sent, reply, call notes...) without a migration.
opportunity_events = Table(
    "opportunity_events",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column(
        "opportunity_id",
        Uuid,
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("kind", Text, nullable=False),
    Column("data", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("actor_id", Uuid, ForeignKey("profiles.id")),
    timestamp("created_at"),
    Index(
        "ix_opportunity_events_opportunity_created_at", "opportunity_id", "created_at"
    ),
)
