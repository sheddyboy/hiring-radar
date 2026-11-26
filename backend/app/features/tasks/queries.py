from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.companies.tables import companies
from app.features.contacts.tables import contacts
from app.features.opportunities.tables import opportunities
from app.features.outreach.tables import outreach_messages
from app.features.signals.tables import company_signals
from app.features.tasks.tables import tasks
from app.features.vacancies.tables import vacancies

# Unsent follow-up statuses a stop withdraws from the queue.
UNSENT = ("draft", "pending", "rejected", "approved")


async def insert_follow_ups(
    conn: AsyncConnection,
    org_id: UUID,
    opportunity_id: UUID,
    dates: list[tuple[int, date]],
) -> int:
    # The scheduled email follow-ups; a step already there is left alone.
    rows = [
        {
            "org_id": org_id,
            "opportunity_id": opportunity_id,
            "kind": "email",
            "step": step,
            "due_on": due,
        }
        for step, due in dates
    ]
    stmt = (
        insert(tasks)
        .values(rows)
        .on_conflict_do_nothing(
            index_elements=["opportunity_id", "step"],
            index_where=tasks.c.step.isnot(None),
        )
        .returning(tasks.c.id)
    )
    return len((await conn.execute(stmt)).all())


async def insert_call(
    conn: AsyncConnection,
    org_id: UUID,
    opportunity_id: UUID,
    due_on: date,
    note: str | None,
    user_id: UUID,
) -> UUID:
    stmt = (
        insert(tasks)
        .values(
            org_id=org_id,
            opportunity_id=opportunity_id,
            kind="call",
            due_on=due_on,
            note=note,
            created_by=user_id,
        )
        .returning(tasks.c.id)
    )
    return (await conn.execute(stmt)).scalar_one()


async def get_task(conn: AsyncConnection, org_id: UUID, task_id: UUID) -> dict | None:
    stmt = select(tasks).where(tasks.c.org_id == org_id, tasks.c.id == task_id)
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def opportunity_tasks(
    conn: AsyncConnection, org_id: UUID, opportunity_id: UUID
) -> list[dict]:
    stmt = (
        select(tasks)
        .where(tasks.c.org_id == org_id, tasks.c.opportunity_id == opportunity_id)
        .order_by(tasks.c.due_on, tasks.c.step.nulls_last(), tasks.c.created_at)
    )
    return [dict(r) for r in (await conn.execute(stmt)).mappings()]


async def update_task(
    conn: AsyncConnection, org_id: UUID, task_id: UUID, values: dict[str, Any]
) -> None:
    stmt = (
        update(tasks)
        .where(tasks.c.org_id == org_id, tasks.c.id == task_id)
        .values(**values, updated_at=func.now())
    )
    await conn.execute(stmt)


async def stop_open_tasks(
    conn: AsyncConnection,
    org_id: UUID,
    opportunity_id: UUID,
    reason: str,
    detail: str,
) -> int:
    # Stops every open email task of the opportunity and withdraws their
    # unsent emails from the queue. Call tasks are the consultant's own and
    # are left for them. Returns how many tasks it stopped.
    stmt = (
        update(tasks)
        .where(
            tasks.c.org_id == org_id,
            tasks.c.opportunity_id == opportunity_id,
            tasks.c.kind == "email",
            tasks.c.status == "open",
        )
        .values(
            status="stopped",
            stop_reason=reason,
            stop_detail=detail,
            stopped_at=func.now(),
            updated_at=func.now(),
        )
        .returning(tasks.c.id)
    )
    ids = [r[0] for r in (await conn.execute(stmt)).all()]
    if ids:
        m = outreach_messages
        await conn.execute(
            update(m)
            .where(m.c.org_id == org_id, m.c.task_id.in_(ids), m.c.status.in_(UNSENT))
            .values(status="stopped", updated_at=func.now())
        )
    return len(ids)


async def withdraw_email(conn: AsyncConnection, org_id: UUID, task_id: UUID) -> None:
    # A skipped task's unsent email leaves the queue.
    m = outreach_messages
    await conn.execute(
        update(m)
        .where(m.c.org_id == org_id, m.c.task_id == task_id, m.c.status.in_(UNSENT))
        .values(status="stopped", updated_at=func.now())
    )


async def company_replied(
    conn: AsyncConnection,
    org_id: UUID,
    company_id: UUID,
    opportunity_id: UUID,
    since: datetime,
) -> bool:
    # Another opportunity at the company was marked replied since `since`.
    o = opportunities
    stmt = select(
        exists().where(
            o.c.org_id == org_id,
            o.c.company_id == company_id,
            o.c.id != opportunity_id,
            o.c.replied_at >= since,
        )
    )
    return bool((await conn.execute(stmt)).scalar())


async def company_touches(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, since: datetime
) -> int:
    # Emails sent to the company since `since`, across its opportunities.
    m, o = outreach_messages, opportunities
    stmt = (
        select(func.count())
        .select_from(m.join(o, (o.c.id == m.c.opportunity_id) & (o.c.org_id == org_id)))
        .where(
            m.c.org_id == org_id,
            o.c.company_id == company_id,
            m.c.status == "sent",
            m.c.sent_at >= since,
        )
    )
    return int((await conn.execute(stmt)).scalar_one())


async def opportunities_with_open_tasks(
    conn: AsyncConnection, org_ids: list[UUID] | Select
) -> list[tuple[UUID, UUID]]:
    # (org_id, opportunity_id) pairs for the sweep; `org_ids` may be a list or
    # a select of ids, like accounts.queries.mode_org_ids().
    stmt = (
        select(tasks.c.org_id, tasks.c.opportunity_id)
        .where(
            tasks.c.org_id.in_(org_ids),
            tasks.c.kind == "email",
            tasks.c.status == "open",
        )
        .distinct()
    )
    return [(r[0], r[1]) for r in (await conn.execute(stmt)).all()]


MAX_TASKS = 200


async def list_tasks(conn: AsyncConnection, org_id: UUID, status: str) -> list[dict]:
    # Tasks in one status across the org with their company, role or news,
    # contact title and follow-up email status. Open ones by due date.
    m = outreach_messages
    stmt = (
        select(
            *tasks.c,
            opportunities.c.project_id,
            companies.c.name.label("company_name"),
            vacancies.c.title.label("vacancy_title"),
            company_signals.c.summary.label("signal_summary"),
            contacts.c.job_title.label("contact_title"),
            m.c.id.label("message_id"),
            m.c.status.label("message_status"),
        )
        .join(
            opportunities,
            (opportunities.c.id == tasks.c.opportunity_id)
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
            (contacts.c.id == opportunities.c.contact_id)
            & (contacts.c.org_id == org_id),
        )
        .outerjoin(m, (m.c.task_id == tasks.c.id) & (m.c.org_id == org_id))
        .where(tasks.c.org_id == org_id, tasks.c.status == status)
    )
    if status == "open":
        stmt = stmt.order_by(tasks.c.due_on, tasks.c.step.nulls_last())
    else:
        stmt = stmt.order_by(tasks.c.updated_at.desc())
    return [dict(r) for r in (await conn.execute(stmt.limit(MAX_TASKS))).mappings()]
