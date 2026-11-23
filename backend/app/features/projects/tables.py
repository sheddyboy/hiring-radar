from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    PrimaryKeyConstraint,
    Table,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.db import metadata

projects = Table(
    "projects",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column("name", Text, nullable=False),
    Column("owner_id", Uuid, ForeignKey("profiles.id"), nullable=False),
    Column("status", Text, nullable=False, server_default="active"),
    Column("target_volume", Integer, nullable=False, server_default="100"),
    # When the scheduler queues discovery and vacancy refresh (schedules.rules).
    # 'default' in any of the three means the org's setting.
    Column("search_frequency", Text, nullable=False, server_default="default"),
    Column("refresh_frequency", Text, nullable=False, server_default="default"),
    # HH:MM in UK time.
    Column("run_time", Text, nullable=False, server_default="default"),
    Column("criteria", JSONB, nullable=False),
    # Set when criteria change, so roles scored before it are rescored.
    Column("criteria_changed_at", DateTime(timezone=True)),
    # The project's Exa webset; every discovery run adds a search to it.
    Column("exa_webset_id", Text, unique=True),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    CheckConstraint("status IN ('active', 'paused', 'archived')", name="status"),
    CheckConstraint("target_volume > 0", name="target_volume"),
    CheckConstraint(
        "search_frequency IN ('default', 'daily', 'weekly', 'manual')",
        name="search_frequency",
    ),
    CheckConstraint(
        "refresh_frequency IN ('default', 'every_4_hours', 'every_12_hours',"
        " 'daily', 'weekly', 'manual')",
        name="refresh_frequency",
    ),
    CheckConstraint(
        "run_time = 'default' OR run_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'",
        name="run_time",
    ),
)

# org_id is repeated here so every tenant table can be filtered by org directly.
project_members = Table(
    "project_members",
    metadata,
    Column(
        "project_id",
        Uuid,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("profile_id", Uuid, ForeignKey("profiles.id"), nullable=False),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column("role", Text, nullable=False, server_default="collaborator"),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    PrimaryKeyConstraint("project_id", "profile_id"),
    CheckConstraint("role IN ('owner', 'collaborator')", name="role"),
)
