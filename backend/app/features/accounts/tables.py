from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Table,
    Text,
    Uuid,
    false,
    func,
    text,
)

from app.db import metadata

organisations = Table(
    "organisations",
    metadata,
    Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()")),
    Column("name", Text, nullable=False),
    # Set only by the demo seed (features/demo/seed.py), which refuses to load
    # or reset any other org.
    Column("is_demo", Boolean, nullable=False, server_default=false()),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
)

# id is the Supabase auth user id (the JWT "sub" claim).
profiles = Table(
    "profiles",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("org_id", Uuid, ForeignKey("organisations.id"), nullable=False, index=True),
    Column("full_name", Text, nullable=False),
    Column("role", Text, nullable=False, server_default="consultant"),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    CheckConstraint("role IN ('admin', 'consultant')", name="role"),
)
