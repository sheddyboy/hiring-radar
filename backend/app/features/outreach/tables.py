from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Table,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

import app.features.tasks.tables  # noqa: F401  (task_id refers to it)
from app.db import metadata
from app.features.companies.tables import timestamp

# Outreach emails for an opportunity (slice 31). Behind the people switch: a
# message is written to a named person and leads with a candidate profile.
# Subject and body never go to logs or audit rows. `facts` are the numbered
# facts a draft was allowed to use; `flags` what the checks found outside them.
# Slice 32 widens `status` (approval and sending); slice 33 adds `follow_up`
# messages, one per task, and `stopped` for an unsent follow-up whose task the
# stop rules ended.
outreach_messages = Table(
    "outreach_messages",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column(
        "opportunity_id",
        Uuid,
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("kind", Text, nullable=False, server_default="first_touch"),
    Column("status", Text, nullable=False, server_default="draft"),
    Column("contact_id", Uuid, ForeignKey("contacts.id", ondelete="SET NULL")),
    Column("candidate_id", Uuid, ForeignKey("candidates.id", ondelete="SET NULL")),
    Column("subject", Text, nullable=False),
    Column("body", Text, nullable=False),
    Column("facts", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("flags", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("run_id", Uuid, ForeignKey("runs.id", ondelete="SET NULL")),
    Column("created_by", Uuid, ForeignKey("profiles.id")),
    Column("edited_by", Uuid, ForeignKey("profiles.id")),
    Column("edited_at", DateTime(timezone=True)),
    # Approval and sending (slice 32). The recipient's address is never copied
    # here: it is read from the contact when sending.
    Column("submitted_by", Uuid, ForeignKey("profiles.id")),
    Column("submitted_at", DateTime(timezone=True)),
    Column("decided_by", Uuid, ForeignKey("profiles.id")),
    Column("decided_at", DateTime(timezone=True)),
    Column("decision_comment", Text),
    Column("sent_at", DateTime(timezone=True)),
    Column("smtp_message_id", Text),
    Column("send_error", Text),
    # The follow-up task this email belongs to (slice 33); null for a first email.
    Column("task_id", Uuid, ForeignKey("tasks.id", ondelete="SET NULL")),
    timestamp("created_at"),
    timestamp("updated_at"),
    CheckConstraint("kind IN ('first_touch', 'follow_up')", name="kind"),
    CheckConstraint(
        "status IN ('draft', 'pending', 'rejected', 'approved', 'sent', 'stopped')",
        name="status",
    ),
    # One first-touch message per opportunity, whatever its status; drafting
    # again replaces it only while it is a draft or rejected.
    Index(
        "uq_outreach_messages_first_touch",
        "opportunity_id",
        unique=True,
        postgresql_where=text("kind = 'first_touch'"),
    ),
    Index(
        "uq_outreach_messages_task",
        "task_id",
        unique=True,
        postgresql_where=text("task_id IS NOT NULL"),
    ),
    Index("ix_outreach_messages_org_status", "org_id", "status", "updated_at"),
    Index(
        "ix_outreach_messages_opportunity_created_at", "opportunity_id", "created_at"
    ),
)
