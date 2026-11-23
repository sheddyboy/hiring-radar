"""A run's budget for Exa searches (news signals, search roles).

Each search is charged what Exa reports, or the per-search estimate when it
reports nothing. Once the next search would pass the cap (the run budget, or
what is left of the month), callers skip it. One exa_calls row per run holds
the total, so the Activity spend reads one line per run, not one per search.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.spend import queries as spend


async def open_budget(conn: AsyncConnection, org_id: UUID) -> dict[str, Any]:
    settings = get_settings()
    spent = await spend.month_spend(conn, org_id, datetime.now(UTC))
    left = await spend.monthly_cap(conn, org_id) - spent
    return {
        "cap": max(0.0, min(settings.exa_run_budget_dollars, left)),
        "spent": 0.0,
        "searches": 0,
        "skipped": 0,
        "reported": True,
    }


def can_search(budget: dict[str, Any]) -> bool:
    # Counts a refusal, so the run can say how many it skipped.
    estimate = get_settings().exa_cost_per_search_estimate
    if budget["spent"] + estimate > budget["cap"]:
        budget["skipped"] += 1
        return False
    return True


def charge(budget: dict[str, Any], cost: float | None) -> None:
    budget["searches"] += 1
    if cost is None:
        budget["reported"] = False
        cost = get_settings().exa_cost_per_search_estimate
    budget["spent"] += cost


def budget_stats(budget: dict[str, Any]) -> dict[str, Any]:
    return {
        "exa_searches": budget["searches"],
        "exa_cost_dollars": round(budget["spent"], 4),
        "exa_cost_source": "exa" if budget["reported"] else "estimate",
        "budget_skipped": budget["skipped"],
    }


async def record_searches(
    conn: AsyncConnection, run: dict[str, Any], budget: dict[str, Any]
) -> None:
    if not budget["searches"]:
        return
    call = await spend.record_call(
        conn,
        run["org_id"],
        kind="search",
        status="completed",
        estimate_dollars=budget["spent"],
        project_id=run["project_id"],
        run_id=run["id"],
        units={"searches": budget["searches"], "skipped": budget["skipped"]},
    )
    await spend.finish_call(
        conn,
        run["org_id"],
        call["id"],
        status="completed",
        cost_dollars=budget["spent"] if budget["reported"] else None,
    )
