"""POST /projects/{id}/discovery/preview: the plan a discovery run would send
Exa, and a few companies Exa matches to its query, before spending on a run.

One fast LLM call compiles the plan; one Exa preview call reads the query.
Exa's preview takes no criteria, so the samples match the query only; the
compiled criteria are what a consultant should check. The plan is saved, and
a run started with its preview_id sends Exa exactly that plan (previewed.py).
"""

import logging
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.auth import CurrentUser, get_current_user
from app.config import get_settings
from app.db import get_conn
from app.features.companies.discovery import plan as planning
from app.features.companies.discovery import preview_queries, previewed
from app.features.companies.discovery.preview_schemas import (
    DiscoveryPreviewOut,
    PreviewCompanyOut,
)
from app.features.companies.domains import domain_from_url
from app.features.demo.limits import UNAVAILABLE, demo_refuses
from app.features.demo.server import require_run_server
from app.features.projects.routes import load_editable
from app.features.projects.schemas import ProjectCriteria
from app.features.spend import queries as spend
from app.integrations.exa import websets
from app.integrations.exa.client import cost_of
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)

router = APIRouter(tags=["discovery"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

# Exa's maximum for a preview.
SAMPLES = 10
DESCRIPTION_CHARS = 200


def sample(item: dict[str, Any]) -> PreviewCompanyOut:
    # Name, site and a short description only: never page text or logos.
    props = item.get("properties") or {}
    company = props.get("company") or {}
    url = props.get("url")
    description = props.get("description") or company.get("about")
    location = company.get("location")
    return PreviewCompanyOut(
        name=company.get("name"),
        domain=domain_from_url(url) if url else None,
        url=url,
        description=description[:DESCRIPTION_CHARS] if description else None,
        location=location if isinstance(location, str) else None,
    )


def unique_samples(items: list[dict[str, Any]]) -> list[PreviewCompanyOut]:
    # Exa's preview can list one company twice (the 26e live check had three
    # companies, each twice), so keep the first per domain, else per URL.
    seen: set[str] = set()
    out = []
    for item in items:
        company = sample(item)
        key = company.domain or company.url or item.get("id") or ""
        if key in seen:
            continue
        seen.add(key)
        out.append(company)
    return out


def exa_criteria(body: dict[str, Any]) -> list[str]:
    search = body.get("search") or {}
    return [
        c["description"] for c in search.get("criteria") or [] if c.get("description")
    ]


async def call_preview(
    conn: AsyncConnection, user: CurrentUser, project_id: UUID, query: str
) -> tuple[dict[str, Any], float, str]:
    # Returns Exa's body, the cost and its source, recorded as an exa_calls row.
    estimate = get_settings().exa_cost_per_search_estimate
    try:
        body = await websets.preview(
            {"query": query, "entity": {"type": "company"}, "count": SAMPLES}
        )
    except httpx.HTTPStatusError as err:
        if err.response.status_code == 422:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Exa could not read the search; make the description more specific",
            ) from err
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Exa preview failed; try again shortly"
        ) from err
    cost = cost_of(body)
    call = await spend.record_call(
        conn,
        user.org_id,
        kind="preview",
        status="completed",
        estimate_dollars=estimate,
        project_id=project_id,
        units={"samples": len(body.get("items") or [])},
    )
    await spend.finish_call(
        conn, user.org_id, call["id"], status="completed", cost_dollars=cost
    )
    return (
        body,
        estimate if cost is None else cost,
        "estimate" if cost is None else "exa",
    )


@router.post("/projects/{project_id}/discovery/preview")
async def preview_discovery(
    project_id: UUID, user: User, conn: Conn
) -> DiscoveryPreviewOut:
    require_run_server(user)
    if demo_refuses("discovery"):
        raise HTTPException(status.HTTP_409_CONFLICT, UNAVAILABLE)
    project, _ = await load_editable(conn, user, project_id)
    settings = get_settings()
    spent = await spend.month_spend(conn, user.org_id, datetime.now(UTC))
    cap = await spend.monthly_cap(conn, user.org_id)
    if spent + settings.exa_cost_per_search_estimate > cap:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Exa monthly budget reached (${spent:.2f} of ${cap:.2f})",
        )
    criteria = ProjectCriteria.model_validate(project["criteria"]).model_dump()
    with chain_span("discovery.preview", str(project_id)) as span:
        span.set_attribute("project.id", str(project_id))
        exa_plan, usage = await planning.compile_plan(criteria)
        body, cost, source = await call_preview(conn, user, project_id, exa_plan.query)
        preview_id = await preview_queries.save_preview(
            conn,
            user.org_id,
            project_id,
            user.user_id,
            previewed.snapshot(criteria),
            exa_plan.model_dump(),
        )
        # Each new preview clears the project's expired ones, so the table
        # holds at most a day of previews per project.
        cleared = await preview_queries.delete_expired(
            conn, user.org_id, project_id, datetime.now(UTC) - previewed.MAX_AGE
        )
        out = DiscoveryPreviewOut(
            preview_id=preview_id,
            query=exa_plan.query,
            criteria=exa_plan.criteria,
            plan_fallback=bool(usage.get("plan_fallback")),
            rules_dropped=usage.get("plan_rules_dropped", 0),
            exa_criteria=exa_criteria(body),
            samples=unique_samples(body.get("items") or []),
            cost_dollars=round(cost, 4),
            cost_source=source,
        )
        set_json_output(
            span,
            {
                "query": out.query,
                "criteria": [c.model_dump() for c in out.criteria],
                "exa_criteria": out.exa_criteria,
                "samples": [s.domain for s in out.samples],
                "cost_dollars": out.cost_dollars,
            },
        )
    logger.info(
        "Discovery preview: %d samples, %d expired previews cleared",
        len(out.samples),
        cleared,
    )
    return out
