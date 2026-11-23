"""vacancy corrections

Revision ID: 1a3c1bbfd063
Revises: b15e50d12300
Create Date: 2026-11-06 21:12:38.250539

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "1a3c1bbfd063"
down_revision: str | Sequence[str] | None = "b15e50d12300"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Consultant corrections that overlay feed values; existing rows get none.
    op.add_column(
        "vacancies",
        sa.Column(
            "corrections",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("vacancies", "corrections")
