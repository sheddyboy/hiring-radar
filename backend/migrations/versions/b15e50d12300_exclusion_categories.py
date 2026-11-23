"""exclusion categories

Revision ID: b15e50d12300
Revises: a376b7c4cb5e
Create Date: 2026-11-06 20:22:12.878465

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b15e50d12300"
down_revision: str | Sequence[str] | None = "a376b7c4cb5e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Existing rows predate categories, so they become 'other'. The default is
    # then dropped: the API always sets a category.
    op.add_column(
        "exclusions",
        sa.Column("category", sa.Text(), nullable=False, server_default="other"),
    )
    op.alter_column("exclusions", "category", server_default=None)
    op.create_check_constraint(
        op.f("ck_exclusions_category"),
        "exclusions",
        "category IN ('client', 'live_assignment', 'do_not_contact', 'restricted',"
        " 'other')",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_exclusions_category"), "exclusions", type_="check")
    op.drop_column("exclusions", "category")
