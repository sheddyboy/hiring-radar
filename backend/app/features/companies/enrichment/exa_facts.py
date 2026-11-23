"""Exa facts for companies Exa has not seen (uploads, manual adds, older rows).

One webset per run, built from an import of those companies with no search,
so Exa only runs our enrichments on them. Their facts go through the same
rules as discovery's: blocked sources dropped, contradictions flagged with
the field left blank. Companies discovery found already have Exa's facts.
"""

import logging
import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies.discovery import gates
from app.features.companies.discovery.items import enrichment_keys, parse_item
from app.features.companies.discovery.plan import ENRICHMENTS
from app.features.companies.discovery.save import fact_evidence
from app.features.companies.domains import domain_from_url
from app.features.companies.enrichment.size import band_from_headcount
from app.features.spend import queries as spend
from app.integrations.exa import imports, websets

logger = logging.getLogger(__name__)

# Our field -> the Exa enrichments that can fill it.
EXA_KEYS = {
    "size_band": ("employees",),
    "funding": ("funding_stage", "funding_date", "ownership"),
    "operating_geographies": ("operating_countries",),
    "hq_location": ("hq_city", "hq_country"),
}
DASHBOARD = "https://websets.exa.ai/websets/"


def exa_wanted(company: dict[str, Any], values: dict[str, Any]) -> set[str]:
    # Fields still blank after the website and Companies House pass. None for
    # a company discovery found through Exa: its facts came with its search.
    if company.get("exa_item_id"):
        return set()
    want: set[str] = set()
    for field in ("size_band", "operating_geographies", "hq_location"):
        if not company.get(field) and field not in values:
            want.add(field)
    has_funding = company.get("funding_note") or company.get("funding_stage")
    if not has_funding and not ({"funding_note", "funding_stage"} & values.keys()):
        want.add("funding")
    return want


def specs_for(fields: set[str]) -> list[dict[str, Any]]:
    keys = sorted({k for f in fields for k in EXA_KEYS[f]})
    return [{**ENRICHMENTS[k], "metadata": {"key": k}} for k in keys]


def affordable(count: int, month_spent: float, monthly_cap: float) -> int:
    settings = get_settings()
    per_item = settings.exa_cost_per_item_estimate
    left = monthly_cap - month_spent
    budget = min(settings.exa_run_budget_dollars, left)
    return max(0, min(count, math.floor(budget / per_item)))


async def fetch_exa_facts(
    conn: AsyncConnection,
    run: dict[str, Any],
    targets: list[tuple[dict[str, Any], set[str]]],
    stats: dict[str, Any],
) -> dict[Any, dict[str, Any]]:
    # targets: (company, wanted fields). Returns company id -> parsed Exa
    # candidate. Within the run and monthly caps; the rest wait for a later run.
    org_id = run["org_id"]
    settings = get_settings()
    spent = await spend.month_spend(conn, org_id, datetime.now(UTC))
    allowed = affordable(len(targets), spent, await spend.monthly_cap(conn, org_id))
    stats["exa_skipped_budget"] = len(targets) - allowed
    targets = targets[:allowed]
    if not targets:
        return {}
    companies = [c for c, _ in targets]
    rows = [{"name": c["name"], "url": f"https://{c['domain']}"} for c in companies]
    metadata = {"org_id": str(org_id), "run_id": str(run["id"])}
    done_import = await imports.create_csv_import(
        rows, f"Hiring Radar enrich {run['id']}", metadata
    )
    await spend.record_call(
        conn,
        org_id,
        kind="import",
        status=done_import["status"],
        estimate_dollars=0,
        exa_id=done_import["id"],
        project_id=run["project_id"],
        run_id=run["id"],
        units={"rows": len(rows)},
    )
    fields = set().union(*(w for _, w in targets))
    specs = specs_for(fields)
    webset = await websets.create_webset(
        {
            "externalId": f"enrich-{run['id']}",
            "title": f"Hiring Radar enrich {run['id']}",
            "metadata": metadata,
            "import": [{"source": "import", "id": done_import["id"]}],
            "enrichments": specs,
        }
    )
    call = await spend.record_call(
        conn,
        org_id,
        kind="enrich_webset",
        status="created",
        estimate_dollars=len(rows) * settings.exa_cost_per_item_estimate,
        exa_id=webset["id"],
        project_id=run["project_id"],
        run_id=run["id"],
        units={"companies": len(rows), "fields": sorted(fields)},
        dashboard_url=DASHBOARD + webset["id"],
    )
    waited = await websets.wait_for_webset(webset["id"], len(rows), len(specs))
    items = waited["items"]
    # Exa reports cost on searches; an import-built webset may carry none,
    # so the row keeps its estimate unless a figure appears.
    await spend.finish_call(
        conn,
        org_id,
        call["id"],
        status="timeout" if waited["timed_out"] else waited["webset"]["status"],
        cost_dollars=None,
        units={"items": len(items)},
    )
    stats["exa_companies"] = len(rows)
    stats["exa_cost_estimate"] = round(float(call["cost_dollars"]), 4)
    keys = enrichment_keys(waited["webset"])
    by_domain = {c["domain"]: c for c in companies}
    found: dict[Any, dict[str, Any]] = {}
    for raw in items:
        candidate = parse_item(raw, keys, {})
        domain = candidate["domain"] or domain_from_url(raw.get("sourceEntityId") or "")
        company = by_domain.get(domain or "")
        if company is not None:
            found[company["id"]] = candidate
    stats["exa_matched"] = len(found)
    return found


def apply_exa(
    found: dict[str, Any],
    candidate: dict[str, Any],
    wanted: set[str],
    criteria: dict[str, Any],
) -> list[dict[str, Any]]:
    # Adds Exa's kept facts to the company's gathered values, sources and
    # evidence. Returns the review flags for its project link.
    settings = get_settings()
    company = found["company"]
    kept, dropped = gates.keep_sourced(candidate["facts"])
    checked = {**candidate, "facts": kept}
    today = datetime.now(UTC).date()
    flags = gates.conflict_flags(
        checked, criteria, today, settings.exa_funding_recent_years
    )
    blank = gates.blanked_fields(flags)

    def value(key: str) -> Any:
        return kept[key]["value"] if key in kept else None

    values: dict[str, Any] = {}
    if "hq_location" in wanted and "hq_location" not in blank:
        place = ", ".join(str(v) for v in (value("hq_city"), value("hq_country")) if v)
        if place:
            values["hq_location"] = place
    if "size_band" in wanted and "size_band" not in blank and value("employees"):
        band = band_from_headcount(value("employees"))
        if band:
            values["size_band"] = band
    if "funding" in wanted:
        for field in ("funding_stage", "funding_date"):
            if field not in blank and value(field):
                values[field] = value(field)
    if "operating_geographies" in wanted and value("operating_countries"):
        values["operating_geographies"] = value("operating_countries")

    sources_for = {
        "hq_location": ("hq_city", "hq_country"),
        "size_band": ("employees",),
        "funding_stage": ("funding_stage",),
        "funding_date": ("funding_date",),
        "operating_geographies": ("operating_countries",),
    }
    for field in values:
        refs = [u for k in sources_for[field] for u in kept.get(k, {}).get("refs", [])]
        if refs:
            found["sources"][field] = refs[0]
            found["values"][field] = values[field]
    used = {k for f in values for k in sources_for[f]}
    found["evidence"] += fact_evidence(
        {
            "evidence": [],
            "domain": company["domain"],
            "facts": {k: v for k, v in kept.items() if k in used},
        }
    )
    found["report"]["exa"] = {
        "item_id": candidate["exa_item_id"],
        "filled": sorted(f for f in values if f in found["sources"]),
        "dropped_unsourced": dropped,
        "flags": [f["code"] for f in flags],
    }
    return flags
