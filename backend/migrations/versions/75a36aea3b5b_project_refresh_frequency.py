"""project refresh frequency

Revision ID: 75a36aea3b5b
Revises: 6b71118ede94
Create Date: 2026-11-07 22:27:17.530895

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "75a36aea3b5b"
down_revision: str | Sequence[str] | None = "6b71118ede94"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Existing projects get the daily refresh they already had from the cron.
    op.add_column(
        "projects",
        sa.Column(
            "refresh_frequency", sa.Text(), server_default="daily", nullable=False
        ),
    )
    op.create_check_constraint(
        op.f("ck_projects_refresh_frequency"),
        "projects",
        "refresh_frequency IN ('daily', 'weekly', 'manual')",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_projects_refresh_frequency"), "projects", type_="check")
    op.drop_column("projects", "refresh_frequency")
