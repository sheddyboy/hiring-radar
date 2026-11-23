"""exa budget and preview

Revision ID: 9752056a0b3f
Revises: 25d262e9631b
Create Date: 2026-11-22 04:36:53.017059

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9752056a0b3f"
down_revision: str | Sequence[str] | None = "25d262e9631b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


OLD_KINDS = ("webset", "webset_search", "import", "enrich_webset", "search", "agent")
NEW_KINDS = (*OLD_KINDS[:5], "preview", "agent")


def kind_check(kinds: tuple[str, ...]) -> str:
    return "kind IN (" + ", ".join(f"'{k}'" for k in kinds) + ")"


def upgrade() -> None:
    """Upgrade schema."""
    # No new tables, so no new RLS. Hand-checked: autogenerate saw only the
    # column, not the server default or the check constraints.
    op.add_column(
        "org_settings",
        sa.Column(
            "exa_monthly_budget_dollars",
            sa.Numeric(precision=10, scale=2),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        op.f("ck_org_settings_exa_monthly_budget_dollars"),
        "org_settings",
        "exa_monthly_budget_dollars >= 0",
    )
    # Discovery defaults to weekly (each run costs Exa credits). Saved rows
    # keep what an admin chose.
    op.alter_column("org_settings", "discovery_frequency", server_default="weekly")
    op.drop_constraint(op.f("ck_exa_calls_kind"), "exa_calls", type_="check")
    op.create_check_constraint(
        op.f("ck_exa_calls_kind"), "exa_calls", kind_check(NEW_KINDS)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM exa_calls WHERE kind = 'preview'")
    op.drop_constraint(op.f("ck_exa_calls_kind"), "exa_calls", type_="check")
    op.create_check_constraint(
        op.f("ck_exa_calls_kind"), "exa_calls", kind_check(OLD_KINDS)
    )
    op.alter_column("org_settings", "discovery_frequency", server_default="daily")
    op.drop_constraint(
        op.f("ck_org_settings_exa_monthly_budget_dollars"),
        "org_settings",
        type_="check",
    )
    op.drop_column("org_settings", "exa_monthly_budget_dollars")
