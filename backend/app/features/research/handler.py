"""The 'research' run: one Exa Agent run about one company, saved as a note.

payload {"company_id": ...}; the company must be in the run's project. The
note holds Exa's output after our checks (checks.py) and never fills company
facts. Spend: refused before Exa when the effort's fixed price would pass the
org's monthly cap; one exa_calls row of kind `agent`.
"""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.projects import queries as project_queries
from app.features.projects.schemas import ProjectCriteria
from app.features.research import checks, prompts, queries
from app.features.research.shapes import OUTPUT_SCHEMA, SOURCED_LISTS, ResearchNotes
from app.features.spend import queries as spend
from app.integrations.exa import agent
from app.integrations.exa.client import cost_of, cost_parts
from app.streaming import emit_event
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)

# Exa's minimum. For fixed-price efforts it caps only paid contact lookups,
# which our prompt and schema never ask for.
MAX_COST_DOLLARS = 1


def payload_company(payload: dict[str, Any]) -> UUID:
    try:
        return UUID(str(payload["company_id"]))
    except (KeyError, ValueError):
        raise ValueError("company_id must be a UUID") from None


def run_body(company: dict[str, Any], criteria: dict[str, Any], effort: str) -> dict:
    return {
        "query": prompts.research_query(company, criteria),
        "systemPrompt": prompts.SYSTEM_PROMPT,
        "effort": effort,
        "outputSchema": OUTPUT_SCHEMA,
        "budget": {"maxCostDollars": MAX_COST_DOLLARS},
    }


def failure(run: dict[str, Any], timed_out: bool) -> str:
    if timed_out:
        return "Exa research took too long and was cancelled"
    error = run.get("error") or {}
    detail = error.get("message") if isinstance(error, dict) else None
    return f"Exa research {run.get('status')}: {detail or run.get('stopReason')}"


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    org_id, project_id, run_id = run["org_id"], run["project_id"], run["id"]
    company_id = payload_company(run["payload"])
    project = await project_queries.get_project(conn, org_id, project_id)
    if project is None:
        raise ValueError("Project not found")
    link = await company_queries.get_project_company(
        conn, org_id, project_id, company_id
    )
    company = await company_queries.get_company(conn, org_id, company_id)
    if link is None or company is None:
        raise ValueError("Company is not in this project")

    effort = get_settings().exa_agent_effort
    estimate = agent.EFFORT_PRICES[effort]
    stats: dict[str, Any] = {"company": company["domain"], "effort": effort}
    spent = await spend.month_spend(conn, org_id, datetime.now(UTC))
    cap = await spend.monthly_cap(conn, org_id)
    if spent + estimate > cap:
        message = f"Exa monthly budget reached (${spent:.2f} of ${cap:.2f})"
        await emit_event(conn, org_id, run_id, "progress", message)
        return {**stats, "stop_reason": "monthly_budget", "month_spend": spent}

    criteria = ProjectCriteria.model_validate(project["criteria"]).model_dump()
    await emit_event(
        conn, org_id, run_id, "progress", f"Researching {company['name']} with Exa"
    )
    with chain_span("research.company", company["domain"]) as span:
        span.set_attribute("company.id", str(company_id))
        span.set_attribute("exa.effort", effort)
        created = await agent.create_run(run_body(company, criteria, effort))
        call = await spend.record_call(
            conn,
            org_id,
            kind="agent",
            status="running",
            estimate_dollars=estimate,
            exa_id=created["id"],
            project_id=project_id,
            run_id=run_id,
        )
        done, timed_out = await agent.wait_for_run(created["id"])
        cost = cost_of(done)
        await spend.finish_call(
            conn,
            org_id,
            call["id"],
            status=str(done.get("status")),
            cost_dollars=cost,
            units={
                **{k: v for k, v in (done.get("usage") or {}).items() if v},
                **cost_parts(done),
            },
        )
        stats.update(
            exa_run_id=created["id"],
            exa_stop_reason=done.get("stopReason"),
            exa_cost_dollars=estimate if cost is None else cost,
            exa_cost_source="estimate" if cost is None else "exa",
        )
        output = done.get("output") or {}
        if done.get("status") != "completed" or not output.get("structured"):
            raise RuntimeError(failure(done, timed_out))
        try:
            raw = ResearchNotes.model_validate(output["structured"])
        except ValidationError as err:
            raise RuntimeError("Exa research returned notes we could not read") from err
        notes, dropped_items = checks.check_notes(raw)
        sources, dropped_sources = checks.check_sources(output.get("grounding") or [])
        set_json_output(
            span,
            {
                "notes": notes.model_dump(),
                "sources": [s.url for s in sources],
                "dropped_items": dropped_items,
                "dropped_sources": dropped_sources,
            },
        )
    await queries.save_research(
        conn,
        org_id,
        {
            "company_id": company_id,
            "project_id": project_id,
            "run_id": run_id,
            "effort": effort,
            "summary": notes.overview,
            "notes": notes.model_dump(),
            "sources": [s.model_dump() for s in sources],
            "cost_dollars": stats["exa_cost_dollars"],
            "cost_source": stats["exa_cost_source"],
        },
    )
    stats.update(
        items=sum(len(getattr(notes, f)) for f in SOURCED_LISTS),
        dropped_items=dropped_items,
        sources=len(sources),
        dropped_sources=dropped_sources,
        stop_reason="completed",
    )
    await emit_event(
        conn,
        org_id,
        run_id,
        "progress",
        f"Saved research on {company['name']} with {len(sources)} sources",
    )
    logger.info("Saved research note: %d sources", len(sources))
    return stats
