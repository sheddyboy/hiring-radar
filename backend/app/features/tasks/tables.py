from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Table,
    Text,
    Uuid,
    text,
)

from app.db import metadata
from app.features.companies.tables import timestamp

# Follow-up tasks for an opportunity (slice 33). Two email follow-ups are
# scheduled when its first email is sent (`step` 1 and 2); a consultant can
# add a call (no step). The stop rules (stops.py) end open tasks and record
# why: stop_detail is short context, never a name or an address. `note` is
# the consultant's own words on a call task and is never sent.
tasks = Table(
    "tasks",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column(
        "opportunity_id",
        Uuid,
        ForeignKey("opportunities.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("kind", Text, nullable=False),
    Column("step", Integer),
    Column("due_on", Date, nullable=False),
    Column("status", Text, nullable=False, server_default="open"),
    Column("note", Text),
    Column("stop_reason", Text),
    Column("stop_detail", Text),
    Column("stopped_at", DateTime(timezone=True)),
    Column("done_at", DateTime(timezone=True)),
    Column("done_by", Uuid, ForeignKey("profiles.id")),
    Column("created_by", Uuid, ForeignKey("profiles.id")),
    timestamp("created_at"),
    timestamp("updated_at"),
    CheckConstraint("kind IN ('email', 'call')", name="kind"),
    CheckConstraint("status IN ('open', 'done', 'skipped', 'stopped')", name="status"),
    CheckConstraint("step IN (1, 2)", name="step"),
    # One task per scheduled step, so scheduling again never duplicates.
    Index(
        "uq_tasks_opportunity_step",
        "opportunity_id",
        "step",
        unique=True,
        postgresql_where=text("step IS NOT NULL"),
    ),
    Index("ix_tasks_org_status_due", "org_id", "status", "due_on"),
    Index("ix_tasks_opportunity", "opportunity_id"),
)
