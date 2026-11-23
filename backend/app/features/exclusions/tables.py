from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)

from app.db import metadata

# Org-wide list of companies and domains that discovery must skip.
# value is stored normalised, so the unique constraint catches duplicates.
exclusions = Table(
    "exclusions",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    # No separate org_id index: the unique constraint below leads with org_id.
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("value", Text, nullable=False),
    # Why it is excluded. A label only: every category blocks discovery alike.
    Column("category", Text, nullable=False),
    Column("reason", Text, nullable=True),
    Column("created_by", Uuid, ForeignKey("profiles.id"), nullable=False),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    CheckConstraint("kind IN ('company', 'domain')", name="kind"),
    CheckConstraint(
        "category IN ('client', 'live_assignment', 'do_not_contact', 'restricted',"
        " 'other')",
        name="category",
    ),
    UniqueConstraint("org_id", "kind", "value"),
)
