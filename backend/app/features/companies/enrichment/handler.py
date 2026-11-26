"""The 'enrich' run handler: fill blank LinkedIn, size, funding and geography
fields on a project's companies, each value with its source.

payload {"company_ids": [...]} names companies to enrich; otherwise the
project's active companies with a blank field that were not tried recently."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from opentelemetry import trace
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.companies.enrichment import exa_facts, queries
from app.features.companies.enrichment.enrich import apply_registration, gather_company
from app.features.companies.enrichment.registry_search import find_registration
from app.features.companies.evidence import evidence_rows
from app.features.projects import queries as project_queries
from app.features.projects.schemas import ProjectCriteria
from app.integrations import companies_house
from app.streaming import emit_event

logger = logging.getLogger(__name__)

# Run stats, all present even when zero. The four field counts say how many
# companies got that field filled.
STATS = (
    "companies",
    "enriched",
    "linkedin_url",
    "size_band",
    "funding",
    "operating_geographies",
    "hq_location",
    "sector",
    "companies_house_by_name",
    "flagged",
    "exa_companies",
    "exa_matched",
    "exa_skipped_budget",
    "evidence",
    "search_failures",
    "dropped",
    "llm_calls",
    "input_tokens",
    "output_tokens",
)


def payload_ids(payload: dict[str, Any]) -> list[UUID] | None:
    ids = payload.get("company_ids")
    if ids is None:
        return None
    if not isinstance(ids, list):
        raise ValueError("company_ids must be a list")
    try:
        return [UUID(str(i)) for i in ids]
    except ValueError:
        raise ValueError("company_ids must be UUIDs") from None


def filled_fields(values: dict[str, Any]) -> set[str]:
    fields = {
        f
        for f in (
            "linkedin_url",
            "size_band",
            "operating_geographies",
            "hq_location",
            "sector",
        )
        if f in values
    }
    if {"funding_note", "funding_stage"} & values.keys():
        fields.add("funding")
    return fields


async def save(
    conn: AsyncConnection, org_id: UUID, found: dict[str, Any], stats: dict[str, int]
) -> None:
    company = found["company"]
    await queries.fill_company_fields(
        conn,
        org_id,
        company["id"],
        found["values"],
        found["sources"],
        found["complete"],
        found["replace"],
    )
    stats["evidence"] += await company_queries.add_evidence(
        conn, org_id, company["id"], evidence_rows(found["evidence"])
    )
    fields = filled_fields(found["values"])
    for field in fields:
        stats[field] += 1
    stats["enriched"] += int(bool(fields))
    for key, value in found["counts"].items():
        stats[key] += value


async def exa_pass(
    conn: AsyncConnection,
    run: dict[str, Any],
    criteria: dict[str, Any],
    results: list[dict[str, Any]],
    flags: dict[Any, list[dict[str, Any]]],
    stats: dict[str, Any],
) -> None:
    # Companies Exa has not seen, still missing size, funding, HQ or
    # geographies after their own site and Companies House.
    if get_settings().exa_api_key is None:
        return
    targets = [
        (f["company"], wanted)
        for f in results
        if (wanted := exa_facts.exa_wanted(f["company"], f["values"]))
    ]
    if not targets:
        return
    await emit_event(
        conn,
        run["org_id"],
        run["id"],
        "progress",
        f"Asking Exa about {len(targets)} companies",
    )
    candidates = await exa_facts.fetch_exa_facts(conn, run, targets, stats)
    wanted_by_id = {c["id"]: w for c, w in targets}
    for found in results:
        company_id = found["company"]["id"]
        candidate = candidates.get(company_id)
        if candidate is None:
            continue
        found_flags = exa_facts.apply_exa(
            found, candidate, wanted_by_id[company_id], criteria
        )
        flags.setdefault(company_id, []).extend(found_flags)
    if stats.get("exa_skipped_budget"):
        await emit_event(
            conn,
            run["org_id"],
            run["id"],
            "progress",
            f"Exa budget reached: {stats['exa_skipped_budget']} companies wait "
            "for a later run",
        )


async def registry_pass(results: list[dict[str, Any]], stats: dict[str, Any]) -> None:
    # Companies House by name and registered address, for companies whose
    # site printed no number we could verify.
    if get_settings().companies_house_api_key is None:
        return
    for found in results:
        company = found["company"]
        if company.get("companies_house_number") or (
            "companies_house_number" in found["sources"]
        ):
            continue
        hq = found["values"].get("hq_location") or company.get("hq_location")
        profile, report = await find_registration(
            company["name"], found.get("legal_names", []), hq
        )
        found["report"]["companies_house_search"] = report
        if profile is not None:
            page = companies_house.PAGE_URL + profile.company_number
            apply_registration(
                company, profile, page, found.get("want", set()), found, report
            )
            evidence = found["evidence"][-1]
            evidence["extract"] = evidence["extract"].replace(
                f"number shown on {page}", "matched by name and registered address"
            )
            stats["companies_house_by_name"] += 1
        # No match is not flagged: brands often trade under another
        # registered name and keep their registered office elsewhere, so in
        # the 26c live check all 8 "no match" companies were UK-registered.


async def run(conn: AsyncConnection, run: dict[str, Any]) -> dict[str, Any]:
    org_id, project_id, run_id = run["org_id"], run["project_id"], run["id"]
    settings = get_settings()
    project = await project_queries.get_project(conn, org_id, project_id)
    if project is None:
        raise ValueError("Project not found")
    criteria = ProjectCriteria.model_validate(project["criteria"]).model_dump()
    retry_before = datetime.now(UTC) - timedelta(days=settings.enrich_retry_days)
    ids = payload_ids(run["payload"])
    selected = await queries.list_companies_to_enrich(
        conn, org_id, project_id, ids, retry_before, settings.enrich_max_companies
    )
    # Say on the run span what was asked, so the trace explains its size.
    span = trace.get_current_span()
    span.set_attribute(
        "enrich.selection", "default" if ids is None else f"named: {len(ids)}"
    )
    span.set_attribute("enrich.companies", len(selected))
    stats: dict[str, Any] = dict.fromkeys(STATS, 0)
    stats["companies"] = len(selected)
    await emit_event(
        conn, org_id, run_id, "progress", f"Enriching {len(selected)} companies"
    )
    limit = asyncio.Semaphore(settings.enrich_concurrency)

    async def gather_one(company: dict[str, Any]) -> dict[str, Any]:
        async with limit:
            return await gather_company(company)

    # 1. Own website and printed company number, many companies at once.
    results: list[dict[str, Any]] = []
    for done, task in enumerate(
        asyncio.as_completed([gather_one(c) for c in selected]), 1
    ):
        results.append(await task)
        await emit_event(
            conn,
            org_id,
            run_id,
            "progress",
            f"Read {done} of {len(selected)} company websites",
            {"done": done},
        )
    # 2. Exa for what is still missing; 3. Companies House by name.
    flags: dict[Any, list[dict[str, Any]]] = {}
    await exa_pass(conn, run, criteria, results, flags, stats)
    await registry_pass(results, stats)
    # 4. Writes, one at a time on the one connection.
    for found in results:
        await save(conn, org_id, found, stats)
        company_flags = flags.get(found["company"]["id"])
        if company_flags:
            stats["flagged"] += 1
            await company_queries.add_review_flags(
                conn, org_id, project_id, found["company"]["id"], company_flags
            )
    await emit_event(
        conn,
        org_id,
        run_id,
        "progress",
        f"Enriched {stats['enriched']} of {len(selected)} companies",
        {"enriched": stats["enriched"]},
    )
    logger.info("Enriched %s of %s companies", stats["enriched"], len(selected))
    return stats
