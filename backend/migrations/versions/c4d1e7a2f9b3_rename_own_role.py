"""own_role column (no-op)

Revision ID: c4d1e7a2f9b3
Revises: b91233399245
Create Date: 2026-11-22 21:00:00.000000

project_vacancies.own_role is created with this name in 94945761fb52. This
revision once renamed it from an earlier name; it is kept as a no-op so
databases that already applied it keep a valid history.
"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "c4d1e7a2f9b3"
down_revision: str | Sequence[str] | None = "b91233399245"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""


def downgrade() -> None:
    """Downgrade schema."""
