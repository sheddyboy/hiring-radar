"""strip contact details from company text

Data only (25 Nov review, finding 2): company summaries and evidence extracts
saved before companies/contact_text.py may hold a sentence with an email or
phone number, such as a site's "For media enquiries contact: ..." line. This
drops those sentences from rows already stored, with the same rules, copied
here so later changes to the app cannot change what this migration did.

Revision ID: 76cabd82e12a
Revises: 757c473ff2a5
Create Date: 2026-11-25 15:04:20.073142

"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "76cabd82e12a"
down_revision: str | Sequence[str] | None = "757c473ff2a5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"\+?\d(?:[\s().-]*\d){8,}")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
# Rows that might hold one: an @ or a run of digits.
MAYBE = r"@|[0-9][0-9 ().-]{8,}"


def strip(text: str) -> str:
    if not (EMAIL.search(text) or PHONE.search(text)):
        return text
    sentences = SENTENCE_END.split(text)
    kept = [s for s in sentences if not (EMAIL.search(s) or PHONE.search(s))]
    return " ".join(kept).strip()


def scrub(table: str, column: str, empty: str | None) -> None:
    # empty: what a cleared value becomes (summary may be null, extract not).
    conn = op.get_bind()
    rows = conn.execute(
        sa.text(f"SELECT id, {column} FROM {table} WHERE {column} ~ :maybe"),
        {"maybe": MAYBE},
    ).all()
    for row_id, value in rows:
        cleaned = strip(value)
        if cleaned != value:
            conn.execute(
                sa.text(f"UPDATE {table} SET {column} = :value WHERE id = :id"),
                {"value": cleaned or empty, "id": row_id},
            )


def upgrade() -> None:
    scrub("companies", "summary", None)
    scrub("evidence", "extract", "")


def downgrade() -> None:
    # Removed contact details are not restored.
    pass
