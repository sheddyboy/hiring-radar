"""project defaults

Revision ID: a376b7c4cb5e
Revises: 94945761fb52
Create Date: 2026-11-06 20:21:28.066652

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a376b7c4cb5e"
down_revision: str | Sequence[str] | None = "94945761fb52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Brief defaults for new projects; existing projects keep their values.
    op.alter_column("projects", "target_volume", server_default="100")
    op.alter_column("projects", "search_frequency", server_default="daily")


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column("projects", "target_volume", server_default="50")
    op.alter_column("projects", "search_frequency", server_default="weekly")
