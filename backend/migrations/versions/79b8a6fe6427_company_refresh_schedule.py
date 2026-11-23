"""company refresh schedule

Revision ID: 79b8a6fe6427
Revises: 5b1c3e9a7d20
Create Date: 2026-11-09 13:49:52.936183

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "79b8a6fe6427"
down_revision: str | Sequence[str] | None = "5b1c3e9a7d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # A company's own refresh schedule. Columns on an existing table, so no RLS
    # step; every existing company follows its projects ('default').
    op.add_column(
        "companies",
        sa.Column(
            "refresh_frequency",
            sa.Text(),
            server_default=sa.text("'default'"),
            nullable=False,
        ),
    )
    op.add_column(
        "companies",
        sa.Column("last_refreshed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "refresh_frequency",
        "companies",
        "refresh_frequency IN ('default', 'every_2_hours', 'every_4_hours',"
        " 'every_12_hours', 'daily')",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        op.f("ck_companies_refresh_frequency"), "companies", type_="check"
    )
    op.drop_column("companies", "last_refreshed_at")
    op.drop_column("companies", "refresh_frequency")
