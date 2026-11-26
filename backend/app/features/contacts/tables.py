from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)

from app.db import metadata
from app.features.companies.tables import timestamp

# People at a company, from a contact provider (slice 29). Personal data:
# only ever stored for a demo org with people features on, never logged, and
# never copied into audit rows or timeline events (they carry the id and job
# title). Deleting the row removes the person everywhere.
contacts = Table(
    "contacts",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column(
        "company_id",
        Uuid,
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("full_name", Text, nullable=False),
    Column("job_title", Text, nullable=False),
    Column("email", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("provider_ref", Text, nullable=False),
    # The person asked not to be emailed again (slice 33). It belongs to the
    # person, so it stops every opportunity that reaches them. Known limit:
    # removing the contact erases it with them.
    Column("unsubscribed_at", DateTime(timezone=True)),
    Column("created_by", Uuid, ForeignKey("profiles.id")),
    timestamp("created_at"),
    UniqueConstraint("company_id", "email"),
)
