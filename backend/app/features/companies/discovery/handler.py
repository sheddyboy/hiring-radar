"""The `discovery` run: one Exa Webset search, then our gates, scores and saves.

Exa does the searching; this run decides what to trust. Plain functions in
a straight line, each step in its own span under run.discovery.
"""

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.companies.discovery import checks, exa_search, previewed, scoring
from app.features.companies.discovery.budget import (
    discovery_count,
    estimate_cost,
    spend_cap,
)
from app.features.companies.discovery.items import enrichment_keys, parse_item
from app.features.companies.discovery.save import save_candidate
from app.features.companies.names import normalise_name
from app.features.projects import queries as project_queries
from app.features.projects.schemas import ProjectCriteria
from app.features.runs import queries as run_queries
from app.features.spend import queries as spend
from app.integrations.exa import websets
from app.integrations.exa.client import cost_of
from app.streaming import emit_event
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)


def run_target(run: dict[str, Any], project: dict[str, Any]) -> int:
    # payload {"target": n} narrows one run; otherwise the project's volume.
    # A scheduled run ({"scheduled": true}, from app.cron) asks for at most
    # exa_scheduled_count, appended to the project's webset.
    target = run["payload"].get("target") or project["target_volume"]
    if not isinstance(target, int) or target < 1:
        raise ValueError("target must be a positive integer")
    if run["payload"].get("scheduled"):
        target = min(target, get_settings().exa_scheduled_count)
    return target


async def progress(
    conn: AsyncConnection,
    run: dict[str, Any],
    message: str,
    data: dict[str, Any] | None = None,
) -> None:
    await emit_event(conn, run["org_id"], run["id"], "progress", message, data)


async def queue_enrichment(
    conn: AsyncConnection, run: dict[str, Any], company_ids: list[str]
) -> bool:
    # New companies get LinkedIn and the company number from an 'enrich' run.
    if not company_ids:
        return False
    queued = await run_queries.create_run(
        conn,
        run["org_id"],
        run["project_id"],
        None,
        "enrich",
        {"company_ids": company_ids},
    )
    return queued is not None


def add(stats: dict[str, Any], counts: dict[str, int]) -> None:
    for key, value in counts.items():
        stats[key] = stats.get(key, 0) + value


async def search_call(
    conn: AsyncConnection,
    run: dict[str, Any],
    project: dict[str, Any],
    criteria: dict[str, Any],
    count: int,
    stats: dict[str, Any],
) -> dict[str, Any]:
    # This run's search: resumed if a crashed attempt already started one.
    found = await spend.find_run_call(conn, run["org_id"], run["id"], "webset_search")
    if found is not None:
        await progress(conn, run, "Resuming the Exa search this run started")
        stats["resumed"] = True
        return found
    with chain_span("discovery.plan", criteria["description"]) as span:
        exa_plan, usage, source = await previewed.run_plan(conn, run, criteria)
        span.set_attribute("plan.source", source["plan_source"])
        set_json_output(span, exa_plan.model_dump())
    add(stats, usage)
    stats.update(source)
    stats["exa_query"] = exa_plan.query
    stats["exa_criteria"] = [c.description for c in exa_plan.criteria]
    await progress(
        conn,
        run,
        f"Searching Exa for {count} companies: {exa_plan.query}",
        {"criteria": stats["exa_criteria"]},
    )
    exclude = await exa_search.exclude_import(conn, run)
    return await exa_search.start_search(conn, run, project, exa_plan, count, exclude)


async def checked_candidates(
    conn: AsyncConnection,
    run: dict[str, Any],
    criteria: dict[str, Any],
    items: list[dict[str, Any]],
    webset: dict[str, Any],
    checks_by_text: dict[str, str],
    stats: dict[str, Any],
) -> list[dict[str, Any]]:
    keys = enrichment_keys(webset)
    linked = await company_queries.list_project_companies(
        conn, run["org_id"], run["project_id"]
    )
    project_names = {normalise_name(c["name"]): c for c in linked}
    seen = checks.new_seen()
    today = datetime.now(UTC).date()
    passed: list[dict[str, Any]] = []
    for raw in items:
        candidate = parse_item(raw, keys, checks_by_text)
        result = await checks.check_candidate(
            conn, run, criteria, candidate, project_names, seen, today
        )
        if result["outcome"] == "passed":
            passed.append(result)
            stats["flagged"] += int(bool(result["flags"]))
        else:
            reason = result["outcome"].removeprefix("dropped:")
            stats[f"dropped_{reason}"] = stats.get(f"dropped_{reason}", 0) + 1
    return passed


async def save_all(
    conn: AsyncConnection, run: dict[str, Any], scored: list[dict[str, Any]], stats
) -> list[str]:
    min_score = get_settings().discovery_min_fit_score
    saved_ids: list[str] = []
    outcomes: dict[str, Any] = {}
    with chain_span("discovery.save", f"{len(scored)} scored") as span:
        for candidate in scored:
            if candidate["fit_score"] < min_score:
                stats["below_threshold"] += 1
                outcomes[candidate["domain"]] = {
                    "outcome": "below_threshold",
                    "fit_score": candidate["fit_score"],
                }
                continue
            result = await save_candidate(conn, run, candidate)
            outcomes[candidate["domain"]] = {
                **result,
                "fit_score": candidate["fit_score"],
                "flags": [f["code"] for f in candidate["flags"]],
            }
            if result["outcome"] == "saved":
                stats["saved"] += 1
                stats["new_companies"] += int(result["created"])
                stats["evidence"] += result["evidence"]
                saved_ids.append(result["company_id"])
            else:
                stats[result["outcome"]] = stats.get(result["outcome"], 0) + 1
        set_json_output(span, outcomes)
    return saved_ids


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    org_id = run["org_id"]
    project = await project_queries.get_project(conn, org_id, run["project_id"])
    if project is None:
        raise ValueError("Project not found")
    criteria = ProjectCriteria.model_validate(project["criteria"]).model_dump()
    target = run_target(run, project)
    stats: dict[str, Any] = dict.fromkeys(
        ("saved", "below_threshold", "flagged", "new_companies", "evidence"), 0
    )
    stats["target"] = target
    stats["scheduled"] = bool(run["payload"].get("scheduled"))

    spent = await spend.month_spend(conn, org_id, datetime.now(UTC))
    monthly_cap = await spend.monthly_cap(conn, org_id)
    count, capped_by = discovery_count(target, spent, monthly_cap, settings)
    stats.update(count=count, count_capped_by=capped_by)
    if count < 1:
        message = f"Exa monthly budget reached (${spent:.2f} of ${monthly_cap:.2f})"
        await progress(conn, run, message)
        return {**stats, "stop_reason": "monthly_budget", "month_spend": spent}

    call = await search_call(conn, run, project, criteria, count, stats)
    stats["exa_search_id"] = call["exa_id"]
    stats["exa_dashboard_url"] = call["dashboard_url"]
    cap = spend_cap(spent, monthly_cap, settings)
    stats["exa_cap_dollars"] = round(cap[0], 2)
    done = await exa_search.finish_search(conn, run, call, cap)
    search, webset = done["search"], done["webset"]
    progress_now = search.get("progress") or {}
    estimate = round(estimate_cost(progress_now, settings), 4)
    cost = cost_of(search)
    stats["exa_cost_estimate"] = estimate
    stats["exa_cost_dollars"] = cost if cost is not None else estimate
    stats["exa_cost_source"] = "exa" if cost is not None else "estimate"
    stats["exa_found"] = progress_now.get("found", 0)
    stats["exa_analyzed"] = progress_now.get("analyzed", 0)

    items = await websets.list_items(webset["id"], search["id"])
    stats["items"] = len(items)
    checks_by_text = call["units"].get("checks") or {}
    passed = await checked_candidates(
        conn, run, criteria, items, webset, checks_by_text, stats
    )
    await progress(
        conn,
        run,
        f"{len(passed)} of {len(items)} companies passed our checks",
        {"passed": len(passed), "flagged": stats["flagged"]},
    )
    scored, counts = await scoring.score_candidates(criteria, passed)
    add(stats, counts)
    saved_ids = await save_all(conn, run, scored, stats)
    await progress(
        conn, run, f"Saved {stats['saved']} companies", {"saved": stats["saved"]}
    )
    stats["enrich_queued"] = await queue_enrichment(conn, run, saved_ids)

    if done["stopped"]:
        stats["stop_reason"] = done["stopped"]
    elif search["status"] == "canceled":
        stats["stop_reason"] = "canceled"
    elif not items:
        stats["stop_reason"] = "no_results"
    else:
        stats["stop_reason"] = "completed"
    logger.info(
        "Discovery saved %s of %s Exa companies (target %s)",
        stats["saved"],
        len(items),
        target,
    )
    return stats
