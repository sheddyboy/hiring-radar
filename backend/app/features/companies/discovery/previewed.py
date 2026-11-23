"""Which plan a discovery run sends Exa: the one its preview compiled, or a new one.

A run started from the preview dialog carries {"preview_id": ...}. Its saved
plan is used only when it belongs to the run's org and project, is under a day
old and the project's company criteria have not changed since; otherwise the
run compiles a new plan and its stats say why (`preview_stale`), so a stale
preview never runs old criteria silently.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.companies.discovery import plan, prompts
from app.features.companies.discovery import preview_queries as queries
from app.features.companies.discovery.shapes import ExaPlan

MAX_AGE = timedelta(hours=24)


def snapshot(criteria: dict[str, Any]) -> dict[str, Any]:
    # The criteria the plan is compiled from, as JSONB stores them, so a saved
    # snapshot compares equal to today's when nothing changed.
    return json.loads(json.dumps(prompts.company_criteria(criteria), default=str))


async def saved_plan(
    conn: AsyncConnection, run: dict[str, Any], criteria: dict[str, Any]
) -> tuple[ExaPlan | None, str | None]:
    # Returns the previewed plan, or None and why it cannot be used.
    try:
        preview_id = UUID(str(run["payload"]["preview_id"]))
    except ValueError:
        return None, "not_found"
    row = await queries.get_preview(conn, run["org_id"], preview_id)
    if row is None or row["project_id"] != run["project_id"]:
        return None, "not_found"
    if datetime.now(UTC) - row["created_at"] > MAX_AGE:
        return None, "expired"
    if row["criteria"] != snapshot(criteria):
        return None, "criteria_changed"
    return ExaPlan.model_validate(row["plan"]), None


async def run_plan(
    conn: AsyncConnection, run: dict[str, Any], criteria: dict[str, Any]
) -> tuple[ExaPlan, dict[str, int], dict[str, str]]:
    # Returns the plan, LLM usage counts and where the plan came from.
    if run["payload"].get("preview_id"):
        exa_plan, stale = await saved_plan(conn, run, criteria)
        if exa_plan is not None:
            return exa_plan, {}, {"plan_source": "preview"}
        exa_plan, usage = await plan.compile_plan(criteria)
        return exa_plan, usage, {"plan_source": "compiled", "preview_stale": stale}
    exa_plan, usage = await plan.compile_plan(criteria)
    return exa_plan, usage, {"plan_source": "compiled"}
