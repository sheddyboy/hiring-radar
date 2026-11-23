"""vacancy score dimensions

Revision ID: 4c94d4e8e57a
Revises: 75a36aea3b5b
Create Date: 2026-11-07

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "4c94d4e8e57a"
down_revision: str | Sequence[str] | None = "75a36aea3b5b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Existing scores start empty; refresh rescores them to fill it in.
    op.add_column(
        "project_vacancies",
        sa.Column(
            "score_dimensions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("project_vacancies", "score_dimensions")
