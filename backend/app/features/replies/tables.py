from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Table,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.db import metadata
from app.features.companies.tables import timestamp

CLASSES = (
    "interested",
    "meeting",
    "not_now",
    "not_interested",
    "referral",
    "out_of_office",
    "unsubscribe",
)

# Replies a consultant pastes onto an opportunity (slice 34), classified by
# the reply_classify run or by the consultant. Personal data: `body` is the
# person's own words, shown on the opportunity only, never logged or copied
# into events or audit rows; deleting the row erases it. `stage_before` is
# the opportunity's stage when the reply was first classified, so a class
# change re-applies its effects from there; `stopped_task_ids` are the
# follow-ups this reply stopped, reopened if it turns out to be an
# out-of-office reply. `referral_role` is a role, never a name.
replies = Table(
    "replies",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column(
        "opportunity_id",
        Uuid,
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("contact_id", Uuid, ForeignKey("contacts.id", ondelete="SET NULL")),
    Column("body", Text, nullable=False),
    Column("received_on", Date, nullable=False),
    Column("class", Text),
    Column("confidence", Text),
    Column("reason", Text),
    Column("next_step", Text),
    Column("return_on", Date),
    Column("referral_role", Text),
    Column("source", Text),
    Column("stage_before", Text),
    Column(
        "stopped_task_ids", JSONB, nullable=False, server_default=text("'[]'::jsonb")
    ),
    Column("run_id", Uuid, ForeignKey("runs.id", ondelete="SET NULL")),
    Column("pasted_by", Uuid, ForeignKey("profiles.id")),
    Column("classified_at", DateTime(timezone=True)),
    Column("overridden_by", Uuid, ForeignKey("profiles.id")),
    timestamp("created_at"),
    timestamp("updated_at"),
    CheckConstraint(
        "class IN ('interested', 'meeting', 'not_now', 'not_interested', "
        "'referral', 'out_of_office', 'unsubscribe')",
        name="class",
    ),
    CheckConstraint("confidence IN ('high', 'medium', 'low')", name="confidence"),
    CheckConstraint("source IN ('llm', 'consultant')", name="source"),
    Index("ix_replies_opportunity_created_at", "opportunity_id", "created_at"),
)
