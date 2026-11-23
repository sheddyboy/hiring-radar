"""run cancelled status

Revision ID: 5b1c3e9a7d20
Revises: c975f646ec1e
Create Date: 2026-11-09 12:30:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5b1c3e9a7d20"
down_revision: str | Sequence[str] | None = "c975f646ec1e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # A queued run someone cancelled. No new table, so no RLS step.
    op.drop_constraint(op.f("ck_runs_status"), "runs", type_="check")
    op.create_check_constraint(
        "status",
        "runs",
        "status IN ('queued', 'running', 'done', 'failed', 'cancelled')",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_runs_status"), "runs", type_="check")
    op.execute(
        "UPDATE runs SET status = 'failed', error = 'Cancelled'"
        " WHERE status = 'cancelled'"
    )
    op.create_check_constraint(
        "status", "runs", "status IN ('queued', 'running', 'done', 'failed')"
    )
