from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.accounts.tables import profiles
from app.features.companies.tables import companies
from app.features.contacts.tables import contacts
from app.features.opportunities.tables import opportunities
from app.features.outreach.tables import outreach_messages
from app.features.signals.tables import company_signals
from app.features.tasks.tables import tasks
from app.features.vacancies.tables import vacancies

# The partial unique index: one first-touch message per opportunity.
FIRST_TOUCH = text("kind = 'first_touch'")
# Drafting again may replace the message only while it is still editable.
REPLACEABLE = ("draft", "rejected")


async def get_draft(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID
) -> dict | None:
    # The opportunity's first-touch message, whatever its status.
    m = outreach_messages
    stmt = select(m).where(
        m.c.org_id == org_id,
        m.c.opportunity_id == opportunity_id,
        m.c.kind == "first_touch",
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def get_message(
    conn: AsyncConnection, org_id: UUID, message_id: UUID
) -> dict | None:
    m = outreach_messages
    stmt = select(m).where(m.c.org_id == org_id, m.c.id == message_id)
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def save_draft(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID, values: dict[str, Any]
) -> UUID | None:
    # Insert the opportunity's first-touch draft, or replace the one there
    # while it is a draft or rejected. None when it was submitted meanwhile.
    m = outreach_messages
    stmt = insert(m).values(
        org_id=org_id, opportunity_id=opportunity_id, kind="first_touch", **values
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["opportunity_id"],
        index_where=FIRST_TOUCH,
        set_={k: stmt.excluded[k] for k in values}
        | {"status": "draft", "decision_comment": None}
        | {"edited_by": None, "edited_at": None, "updated_at": func.now()},
        where=(m.c.org_id == org_id) & m.c.status.in_(REPLACEABLE),
    ).returning(m.c.id)
    return (await conn.execute(stmt)).scalar_one_or_none()


async def save_follow_up(
    conn: AsyncConnection,
    org_id: UUID,
    opportunity_id: UUID,
    task_id: UUID,
    values: dict[str, Any],
) -> UUID | None:
    # The task's follow-up email, inserted or replaced while it is a draft or
    # rejected. None when it was submitted (or stopped) meanwhile.
    m = outreach_messages
    stmt = insert(m).values(
        org_id=org_id,
        opportunity_id=opportunity_id,
        kind="follow_up",
        task_id=task_id,
        **values,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=["task_id"],
        index_where=m.c.task_id.isnot(None),
        set_={k: stmt.excluded[k] for k in values}
        | {"status": "draft", "decision_comment": None}
        | {"edited_by": None, "edited_at": None, "updated_at": func.now()},
        where=(m.c.org_id == org_id) & m.c.status.in_(REPLACEABLE),
    ).returning(m.c.id)
    return (await conn.execute(stmt)).scalar_one_or_none()


async def opportunity_messages(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID
) -> list[dict]:
    # Every email of the opportunity, oldest first: the first, then follow-ups.
    m = outreach_messages
    stmt = (
        select(m)
        .where(m.c.org_id == org_id, m.c.opportunity_id == opportunity_id)
        .order_by(m.c.created_at)
    )
    return [dict(r) for r in (await conn.execute(stmt)).mappings()]


async def update_message(
    conn: AsyncConnection, org_id: UUID, message_id: UUID, values: dict[str, Any]
) -> None:
    m = outreach_messages
    stmt = (
        update(m)
        .where(m.c.org_id == org_id, m.c.id == message_id)
        .values(**values, updated_at=func.now())
    )
    await conn.execute(stmt)


MAX_QUEUE = 200


async def list_queue(conn: AsyncConnection, org_id: UUID, status: str) -> list[dict]:
    # Messages in one status across the org, newest first, with their company,
    # role or news, contact and the people who submitted and decided.
    m = outreach_messages
    submitter = profiles.alias("submitter")
    decider = profiles.alias("decider")
    stmt = (
        select(
            *m.c,
            opportunities.c.project_id,
            companies.c.name.label("company_name"),
            vacancies.c.title.label("vacancy_title"),
            company_signals.c.summary.label("signal_summary"),
            contacts.c.full_name.label("contact_name"),
            contacts.c.job_title.label("contact_title"),
            submitter.c.full_name.label("submitted_by_name"),
            decider.c.full_name.label("decided_by_name"),
            tasks.c.step,
        )
        .join(
            opportunities,
            (opportunities.c.id == m.c.opportunity_id)
            & (opportunities.c.org_id == org_id),
        )
        .join(
            companies,
            (companies.c.id == opportunities.c.company_id)
            & (companies.c.org_id == org_id),
        )
        .outerjoin(
            vacancies,
            (vacancies.c.id == opportunities.c.vacancy_id)
            & (vacancies.c.org_id == org_id),
        )
        .outerjoin(
            company_signals,
            (company_signals.c.id == opportunities.c.signal_id)
            & (company_signals.c.org_id == org_id),
        )
        .outerjoin(
            contacts,
            (contacts.c.id == m.c.contact_id) & (contacts.c.org_id == org_id),
        )
        .outerjoin(
            submitter,
            (submitter.c.id == m.c.submitted_by) & (submitter.c.org_id == org_id),
        )
        .outerjoin(
            decider,
            (decider.c.id == m.c.decided_by) & (decider.c.org_id == org_id),
        )
        .outerjoin(tasks, (tasks.c.id == m.c.task_id) & (tasks.c.org_id == org_id))
        .where(m.c.org_id == org_id, m.c.status == status)
        .order_by(m.c.updated_at.desc())
        .limit(MAX_QUEUE)
    )
    return [dict(r) for r in (await conn.execute(stmt)).mappings()]
