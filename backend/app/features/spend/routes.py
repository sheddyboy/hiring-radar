"""Exa spend for the org.

GET/PUT /settings/exa-budget: the org's monthly cap; everyone reads it, admins
change it. GET /spend/summary: this month's spend against the cap, for the
Activity page. Exa's figures are estimates and its billing lags by hours, so
the Exa dashboard stays the record.
"""

import logging
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.config import get_settings
from app.db import get_conn
from app.features.spend import queries
from app.features.spend.schemas import (
    ExaBudgetIn,
    ExaBudgetOut,
    ExaCallOut,
    KindSpendOut,
    ProjectSpendOut,
    SpendSummaryOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["spend"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


async def budget_out(conn: AsyncConnection, org_id: UUID) -> ExaBudgetOut:
    default = get_settings().exa_monthly_budget_dollars
    saved = await queries.saved_monthly_cap(conn, org_id)
    return ExaBudgetOut(
        monthly_budget_dollars=default if saved is None else saved,
        is_default=saved is None,
        default_dollars=default,
    )


@router.get("/settings/exa-budget")
async def get_budget(user: User, conn: Conn) -> ExaBudgetOut:
    return await budget_out(conn, user.org_id)


@router.put("/settings/exa-budget")
async def put_budget(body: ExaBudgetIn, user: User, conn: Conn) -> ExaBudgetOut:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can change this")
    before = await queries.saved_monthly_cap(conn, user.org_id)
    dollars = body.monthly_budget_dollars
    await queries.save_monthly_cap(conn, user.org_id, user.user_id, dollars)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "org_settings",
        user.org_id,
        "update",
        before={"exa_monthly_budget_dollars": before},
        after={"exa_monthly_budget_dollars": dollars},
    )
    logger.info("Org Exa monthly budget updated")
    return await budget_out(conn, user.org_id)


def totals(rows: list[dict[str, Any]], key: str) -> dict[Any, dict[str, Any]]:
    # Sums calls and dollars by one column of the month's breakdown rows.
    out: dict[Any, dict[str, Any]] = {}
    for row in rows:
        line = out.setdefault(row[key], {"row": row, "calls": 0, "dollars": 0.0})
        line["calls"] += row["calls"]
        line["dollars"] += row["dollars"]
    return out


def summarise(
    rows: list[dict[str, Any]], recent: list[dict[str, Any]], cap: float, now: datetime
) -> SpendSummaryOut:
    by_kind = [
        KindSpendOut(kind=kind, calls=line["calls"], dollars=round(line["dollars"], 4))
        for kind, line in totals(rows, "kind").items()
    ]
    by_project = [
        ProjectSpendOut(
            project_id=project_id,
            project_name=line["row"]["project_name"],
            calls=line["calls"],
            dollars=round(line["dollars"], 4),
        )
        for project_id, line in totals(rows, "project_id").items()
    ]
    return SpendSummaryOut(
        month_start=queries.month_start(now),
        monthly_budget_dollars=cap,
        spent_dollars=round(sum(r["dollars"] for r in rows), 4),
        estimated_dollars=round(
            sum(r["dollars"] for r in rows if r["cost_source"] == "estimate"), 4
        ),
        by_kind=sorted(by_kind, key=lambda line: -line.dollars),
        by_project=sorted(by_project, key=lambda line: -line.dollars),
        recent=[ExaCallOut(**call) for call in recent],
    )


@router.get("/spend/summary")
async def get_summary(user: User, conn: Conn) -> SpendSummaryOut:
    now = datetime.now(UTC)
    rows = await queries.month_breakdown(conn, user.org_id, now)
    recent = await queries.recent_calls(conn, user.org_id)
    cap = await queries.monthly_cap(conn, user.org_id)
    return summarise(rows, recent, cap, now)
