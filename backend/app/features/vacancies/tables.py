from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.db import metadata
from app.features.companies.tables import timestamp

# One row per role per company and source. Shared by every project in the org
# that monitors the company; project relevance lives in project_vacancies (09b).
vacancies = Table(
    "vacancies",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False),
    Column(
        "company_id",
        Uuid,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("source", Text, nullable=False),
    Column("source_job_id", Text, nullable=False),
    Column("url", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("location", Text),
    Column("workplace_model", Text),
    Column("employment_type", Text),
    # Derived from the title by matching rules (slice 09b), never by sources.
    Column("seniority", Text),
    Column("description_extract", Text),
    Column("posted_at", DateTime(timezone=True)),
    timestamp("first_seen_at"),
    Column("last_verified_at", DateTime(timezone=True)),
    # Search roles only (slice 19): when a search last returned it. Nothing
    # verifies them, so they close after a while unseen instead.
    Column("last_seen_at", DateTime(timezone=True)),
    # Last time a tracked field changed. A role is rescored when this is newer
    # than its project_vacancies.scored_at.
    timestamp("changed_at"),
    Column("closes_at", DateTime(timezone=True)),
    Column("status", Text, nullable=False, server_default="verified_live"),
    # ATS feeds are the employer's own; careers pages (slice 10) may set this.
    Column("is_agency_ad", Boolean, nullable=False, server_default=false()),
    Column("duplicate_of", Uuid, ForeignKey("vacancies.id", ondelete="SET NULL")),
    # Consultant corrections by field name. They overlay the feed values on
    # read and in scoring, so a refresh never reverts them (slice 15).
    Column("corrections", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    timestamp("created_at"),
    timestamp("updated_at"),
    CheckConstraint(
        "status IN ('verified_live', 'possibly_live', 'closed', 'unverified')",
        name="status",
    ),
    CheckConstraint(
        "workplace_model IN ('onsite', 'hybrid', 'remote')", name="workplace_model"
    ),
    # Reruns update the same row instead of adding a duplicate.
    UniqueConstraint("company_id", "source", "source_job_id"),
    Index("ix_vacancies_org_id_company_id_status", "org_id", "company_id", "status"),
)

# A vacancy's relevance to one project. Every scored role is kept, so reruns
# never pay to rescore it; a rescore keeps the consultant's review fields.
project_vacancies = Table(
    "project_vacancies",
    metadata,
    Column(
        "project_id",
        Uuid,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "vacancy_id",
        Uuid,
        ForeignKey("vacancies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column("relevance_score", Integer, nullable=False),
    Column("score_reasons", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    # One {dimension, score, reason} per DIMENSIONS entry, in that order. Empty
    # for manual roles and for roles scored before slice 17.
    Column(
        "score_dimensions", JSONB, nullable=False, server_default=text("'[]'::jsonb")
    ),
    Column("own_role", Boolean, nullable=False, server_default=false()),
    Column("review_status", Text, nullable=False, server_default="new"),
    timestamp("scored_at"),
    timestamp("created_at"),
    timestamp("updated_at"),
    PrimaryKeyConstraint("project_id", "vacancy_id"),
    CheckConstraint("relevance_score BETWEEN 0 AND 100", name="relevance_score"),
    CheckConstraint(
        "review_status IN ('new', 'reviewed', 'dismissed')", name="review_status"
    ),
)

# What happened to a vacancy and when. actor_id null means the system did it.
vacancy_events = Table(
    "vacancy_events",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column(
        "vacancy_id",
        Uuid,
        ForeignKey("vacancies.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("kind", Text, nullable=False),
    Column("data", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("actor_id", Uuid, ForeignKey("profiles.id")),
    timestamp("created_at"),
    CheckConstraint(
        "kind IN ('first_seen', 'verified', 'changed', 'closed', 'reopened', 'edited')",
        name="kind",
    ),
    Index("ix_vacancy_events_vacancy_id_created_at", "vacancy_id", "created_at"),
)
