"""The run's Exa side: exclude import, the project's webset, one search.

Every Exa object the run creates is recorded in exa_calls as soon as Exa
returns its id, so a rerun of the same run resumes its search instead of
paying for another.
"""

import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.companies.discovery import plan as planning
from app.features.companies.discovery.budget import estimate_cost
from app.features.companies.discovery.shapes import ExaPlan
from app.features.exclusions import queries as exclusion_queries
from app.features.projects import queries as project_queries
from app.features.spend import queries as spend
from app.integrations.exa import imports, websets
from app.integrations.exa.client import cost_of, cost_parts
from app.streaming import emit_event

logger = logging.getLogger(__name__)

# Exa keeps imports; an unchanged list is reused for this long.
IMPORT_REUSE_DAYS = 7
CONFLICT = 409
DASHBOARD = "https://websets.exa.ai/websets/"


def exclude_rows(
    exclusions: list[dict[str, Any]], linked: list[dict[str, Any]]
) -> list[dict[str, str]]:
    # Domain exclusions and the project's companies, by URL (Exa's identifier).
    # Name-only exclusions cannot go to Exa; our own gate still applies them.
    rows = {
        e["value"]: {"name": "", "url": f"https://{e['value']}"}
        for e in exclusions
        if e["kind"] == "domain"
    }
    for company in linked:
        rows[company["domain"]] = {
            "name": company["name"],
            "url": f"https://{company['domain']}",
        }
    return [rows[d] for d in sorted(rows)]


def rows_hash(rows: list[dict[str, str]]) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


async def exclude_import(
    conn: AsyncConnection, run: dict[str, Any]
) -> list[dict[str, str]]:
    # Returns Exa's `exclude` list: one import, reused while unchanged.
    org_id, project_id = run["org_id"], run["project_id"]
    rows = exclude_rows(
        await exclusion_queries.list_exclusions(conn, org_id),
        await company_queries.list_project_companies(conn, org_id, project_id),
    )
    if not rows:
        return []
    content_hash = rows_hash(rows)
    since = datetime.now(UTC) - timedelta(days=IMPORT_REUSE_DAYS)
    found = await spend.find_import(conn, org_id, project_id, content_hash, since)
    if found:
        return [{"source": "import", "id": found["exa_id"]}]
    done = await imports.create_csv_import(
        rows,
        f"Hiring Radar exclude {project_id}",
        {"org_id": str(org_id), "project_id": str(project_id)},
    )
    await spend.record_call(
        conn,
        org_id,
        kind="import",
        status=done["status"],
        estimate_dollars=0,
        exa_id=done["id"],
        project_id=project_id,
        run_id=run["id"],
        units={"rows": len(rows), "hash": content_hash},
    )
    return [{"source": "import", "id": done["id"]}]


async def start_search(
    conn: AsyncConnection,
    run: dict[str, Any],
    project: dict[str, Any],
    exa_plan: ExaPlan,
    count: int,
    exclude: list[dict[str, str]],
) -> dict[str, Any]:
    # Creates the project's webset on its first run, else appends a search.
    # Returns the exa_calls row for the search.
    body = planning.search_body(exa_plan, count, exclude)
    webset_id = project.get("exa_webset_id")
    if webset_id is None:
        try:
            webset = await websets.create_webset(
                {
                    "externalId": str(project["id"]),
                    "title": f"Hiring Radar: {project['name']}",
                    "metadata": {
                        "org_id": str(run["org_id"]),
                        "project_id": str(project["id"]),
                    },
                    "search": body,
                    "enrichments": planning.enrichment_specs(),
                }
            )
            search_id = webset["searches"][0]["id"]
        except httpx.HTTPStatusError as err:
            # The webset exists from a run that crashed before saving its id.
            if err.response.status_code != CONFLICT:
                raise
            webset = await websets.get_webset(str(project["id"]))
            search_id = None
        webset_id = webset["id"]
        await project_queries.update_project(
            conn, run["org_id"], project["id"], {"exa_webset_id": webset_id}
        )
    else:
        search_id = None
    if search_id is None:
        search = await websets.create_search(webset_id, {**body, "behavior": "append"})
        search_id = search["id"]
    return await spend.record_call(
        conn,
        run["org_id"],
        kind="webset_search",
        status="created",
        estimate_dollars=count * get_settings().exa_cost_per_item_estimate,
        exa_id=search_id,
        project_id=project["id"],
        run_id=run["id"],
        # The criteria's tags, so a resumed run can still compare verdicts.
        units={
            "count": count,
            "webset_id": webset_id,
            "checks": {c.description: c.checks for c in exa_plan.criteria},
        },
        dashboard_url=DASHBOARD + webset_id,
    )


def progress_reporter(
    conn: AsyncConnection, run: dict[str, Any], webset_id: str, cap: float
):
    seen: set[str] = set()
    last: dict[str, Any] = {}

    async def on_progress(search: dict[str, Any]) -> None:
        progress = search.get("progress") or {}
        state = {
            "status": search["status"],
            "found": progress.get("found", 0),
            "analyzed": progress.get("analyzed", 0),
        }
        if state == last:
            return
        last.update(state)
        estimate = estimate_cost(state, get_settings())
        if search["status"] in ("created", "pending"):
            message = "Waiting for Exa to start the search"
        else:
            message = (
                f"Exa found {state['found']} of {search.get('count')}, "
                f"{state['analyzed']} analysed"
            )
            # A replayed demo search costs nothing, so no live estimate there.
            if get_settings().demo_mode != "replay":
                message += f", about ${estimate:.2f} so far (cap ${cap:.2f})"
        state["cost_estimate"] = round(estimate, 4)
        await emit_event(conn, run["org_id"], run["id"], "progress", message, state)
        if not state["found"]:
            return
        for item in await websets.list_items(webset_id, search["id"], traced=False):
            company = (item.get("properties") or {}).get("company") or {}
            if item["id"] in seen or not company.get("name"):
                continue
            seen.add(item["id"])
            url = (item.get("properties") or {}).get("url") or ""
            await emit_event(
                conn,
                run["org_id"],
                run["id"],
                "progress",
                f"Found {company['name']} ({url.removeprefix('https://')})",
                {"exa_item_id": item["id"]},
            )

    return on_progress


async def finish_search(
    conn: AsyncConnection,
    run: dict[str, Any],
    call: dict[str, Any],
    cap: tuple[float, str],
) -> dict[str, Any]:
    # Waits for the search (and its enrichments), records its cost, and
    # returns {"webset", "search", "stopped"}. cap is (dollars, reason): the
    # search is cancelled once its estimated cost reaches it, since Exa only
    # reports the real cost at the end.
    webset_id = call["units"]["webset_id"]
    dollars, reason = cap
    settings = get_settings()

    def stop_when(search: dict[str, Any]) -> str | None:
        spent = estimate_cost(search.get("progress") or {}, settings)
        return reason if spent >= dollars else None

    done = await websets.wait_for_search(
        webset_id,
        call["exa_id"],
        progress_reporter(conn, run, webset_id, dollars),
        stop_when=stop_when,
    )
    search = done["search"]
    progress = search.get("progress") or {}
    cost = cost_of(search)
    if done["stopped"] in ("run_budget", "monthly_budget"):
        kind = "run" if done["stopped"] == "run_budget" else "monthly"
        await emit_event(
            conn,
            run["org_id"],
            run["id"],
            "progress",
            f"Stopped the Exa search at the ${dollars:.2f} {kind} cap; kept the "
            f"{progress.get('found', 0)} companies it found",
            {"stopped": done["stopped"], "cap_dollars": dollars},
        )
    if cost is not None and cost > 1.5 * float(call["cost_dollars"] or 0):
        logger.warning(
            "Exa search cost %.2f, over 1.5x the %.2f estimate",
            cost,
            float(call["cost_dollars"]),
        )
    await spend.finish_call(
        conn,
        run["org_id"],
        call["id"],
        status=search["status"],
        cost_dollars=cost,
        units={
            "found": progress.get("found", 0),
            "analyzed": progress.get("analyzed", 0),
            **cost_parts(search),
        },
    )
    return done
