"""company ats origin

Revision ID: e4b682382a6c
Revises: 9fd59068a3f8
Create Date: 2026-11-08 21:31:47.446020

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e4b682382a6c"
down_revision: str | Sequence[str] | None = "9fd59068a3f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("companies", sa.Column("ats_origin", sa.Text(), nullable=True))
    op.create_check_constraint(
        "ats_origin",
        "companies",
        "ats_origin IN ('consultant', 'detected', 'probed')",
    )
    # A board a consultant set has an update_ats audit row naming it; any other
    # saved board came from detection or probing, which kept no record of which.
    op.execute(
        """
        UPDATE companies c
        SET ats_origin = CASE WHEN EXISTS (
            SELECT 1 FROM audit_log a
            WHERE a.org_id = c.org_id
              AND a.entity = 'company'
              AND a.entity_id = c.id
              AND a.action = 'update_ats'
              AND a.after ->> 'ats_provider' = c.ats_provider
              AND a.after ->> 'ats_board' = c.ats_board
        ) THEN 'consultant' ELSE 'detected' END
        WHERE c.ats_provider IS NOT NULL AND c.ats_board IS NOT NULL
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("ck_companies_ats_origin", "companies", type_="check")
    op.drop_column("companies", "ats_origin")
