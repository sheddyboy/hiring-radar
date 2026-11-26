"""What "Run schedule check now" would queue, and its Exa cost, before it
queues anything (25 Nov review, finding 8). Pure: no I/O.

Estimates use the same numbers the runs use: a scheduled discovery asks Exa
for discovery_count() companies at exa_cost_per_item_estimate each, capped by
the run budget and what is left of the month, and the month left shrinks run
by run; a refresh (when it searches for roles) and a news check make about
one Exa search per monitored company. They are estimates: Exa reports real
costs only when a run ends.
"""

from typing import Any
from uuid import UUID

from app.config import Settings
from app.features.companies.discovery.budget import discovery_count


def run_estimate(
    kind: str, project: dict[str, Any], spent: float, cap: float, settings: Settings
) -> float:
    # Dollars of Exa this run would use, given the month's spend so far.
    if kind == "discovery":
        target = min(project["target_volume"], settings.exa_scheduled_count)
        count, _ = discovery_count(target, spent, cap, settings)
        return count * settings.exa_cost_per_item_estimate
    searches = project.get("monitored_count") or 0
    if kind == "refresh" and not settings.search_roles_enabled:
        searches = 0
    return min(searches * settings.exa_cost_per_search_estimate, max(0.0, cap - spent))


def preview(
    due: list[tuple[dict[str, Any], str]],
    company_hosts: dict[tuple[UUID, UUID], list[str]],
    active: set[tuple[UUID, str]],
    names: dict[UUID, str],
    month_spent: float,
    monthly_cap: float,
    settings: Settings,
) -> dict[str, Any]:
    # due: (project row, kind) from cron.due_project_runs; company_hosts from
    # cron.due_company_hosts; active: (project_id, kind) already queued or
    # running, which the check skips; names: project names by id.
    items: list[dict[str, Any]] = []
    spent = month_spent
    for project, kind in due:
        skipped = (project["id"], kind) in active
        cost = (
            0.0
            if skipped
            else run_estimate(kind, project, spent, monthly_cap, settings)
        )
        spent += cost
        items.append(
            {
                "project_id": project["id"],
                "project_name": project["name"],
                "kind": kind,
                "companies": project.get("monitored_count")
                if kind != "discovery"
                else None,
                "already_active": skipped,
                "exa_estimate": round(cost, 2),
            }
        )
    for (_, project_id), company_ids in company_hosts.items():
        skipped = (project_id, "refresh") in active
        searches = (
            0 if skipped or not settings.search_roles_enabled else len(company_ids)
        )
        cost = min(
            searches * settings.exa_cost_per_search_estimate,
            max(0.0, monthly_cap - spent),
        )
        spent += cost
        items.append(
            {
                "project_id": project_id,
                "project_name": names.get(project_id, ""),
                "kind": "company_refresh",
                "companies": len(company_ids),
                "already_active": skipped,
                "exa_estimate": round(cost, 2),
            }
        )
    queued = [i for i in items if not i["already_active"]]
    return {
        "items": items,
        "runs_to_queue": len(queued),
        "exa_estimate": round(sum(i["exa_estimate"] for i in queued), 2),
        "month_spent": round(month_spent, 2),
        "monthly_cap": round(monthly_cap, 2),
    }
