from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    Table,
    Text,
    Uuid,
    func,
)

from app.db import metadata

# An org's default schedule, which projects use unless they set their own.
# No row means the defaults in schedules.rules.ORG_DEFAULTS. Admins edit it.
org_settings = Table(
    "org_settings",
    metadata,
    Column("org_id", Uuid, ForeignKey("organisations.id"), primary_key=True),
    Column("discovery_frequency", Text, nullable=False, server_default="weekly"),
    Column("refresh_frequency", Text, nullable=False, server_default="daily"),
    # HH:MM in UK time.
    Column("run_time", Text, nullable=False, server_default="07:00"),
    # Day weekly schedules run on, Monday = 0.
    Column("weekly_day", SmallInteger, nullable=False, server_default="0"),
    # The org's Exa spend cap per calendar month (UK time). Null means the
    # EXA_MONTHLY_BUDGET_DOLLARS default. Set in Settings, read by spend.
    Column("exa_monthly_budget_dollars", Numeric(10, 2)),
    Column("updated_by", Uuid, ForeignKey("profiles.id"), nullable=True),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    CheckConstraint(
        "discovery_frequency IN ('daily', 'weekly', 'manual')",
        name="discovery_frequency",
    ),
    CheckConstraint(
        "refresh_frequency IN"
        " ('every_4_hours', 'every_12_hours', 'daily', 'weekly', 'manual')",
        name="refresh_frequency",
    ),
    CheckConstraint("run_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'", name="run_time"),
    CheckConstraint("weekly_day BETWEEN 0 AND 6", name="weekly_day"),
    CheckConstraint(
        "exa_monthly_budget_dollars >= 0", name="exa_monthly_budget_dollars"
    ),
)
