"""One Exa candidate through our gates, each in its own discovery.item span.

The span's output says which gate dropped the company, or what passed with
which flags, so a trace answers "why was this company saved or dropped".
"""

from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.companies.discovery import gates
from app.features.companies.discovery.items import iso, keyword_text
from app.features.companies.domains import domain_from_url
from app.features.companies.names import normalise_name
from app.features.companies.website import (
    find_site_facts,
    registry_evidence,
    verified_company_number,
)
from app.features.exclusions import queries as exclusion_queries
from app.tracing import chain_span, set_json_output, trace_url


def new_seen() -> dict[str, dict[str, Any]]:
    # What this run has already passed, so repeats are caught across items.
    return {"domains": {}, "names": {}}


def report(candidate: dict[str, Any], kept: dict[str, Any]) -> dict[str, Any]:
    return {
        "verdicts": [
            {
                "criterion": v["criterion"],
                "checks": v["checks"],
                "satisfied": v["satisfied"],
                "ref_urls": [trace_url(u) for u in v["refs"]],
            }
            for v in candidate["verdicts"]
        ],
        "facts": {
            key: {
                "value": iso(found["value"]),
                "ref_urls": [trace_url(u) for u in found["refs"]],
                "kept": key in kept,
            }
            for key, found in candidate["facts"].items()
        },
        "gates": {},
        "flags": [],
        "outcome": None,
    }


async def check_candidate(
    conn: AsyncConnection,
    run: dict[str, Any],
    criteria: dict[str, Any],
    candidate: dict[str, Any],
    project_names: dict[str, dict[str, Any]],
    seen: dict[str, dict[str, Any]],
    today: date,
) -> dict[str, Any]:
    # Returns the candidate with "outcome" ("passed" or "dropped:<reason>"),
    # plus site, final domain, kept facts, flags and evidence when it passed.
    # project_names: normalised name -> company already in the project.
    label = f"{candidate['name']} ({candidate['domain']})"
    with chain_span("discovery.item", label) as span:
        span.set_attribute("exa.item_id", candidate["exa_item_id"])
        if candidate["domain"]:
            span.set_attribute("company.domain", candidate["domain"])
        kept, dropped = gates.keep_sourced(candidate["facts"])
        out = report(candidate, kept)
        result = await run_gates(
            conn, run, criteria, candidate, kept, project_names, seen, today, out
        )
        out["gates"]["unsourced_facts"] = dropped
        out["outcome"] = result["outcome"]
        out["flags"] = [f["code"] for f in result.get("flags", [])]
        set_json_output(span, out)
    return result


def dropped(candidate: dict[str, Any], reason: str) -> dict[str, Any]:
    return {**candidate, "outcome": f"dropped:{reason}"}


async def run_gates(
    conn: AsyncConnection,
    run: dict[str, Any],
    criteria: dict[str, Any],
    candidate: dict[str, Any],
    kept: dict[str, Any],
    project_names: dict[str, dict[str, Any]],
    seen: dict[str, dict[str, Any]],
    today: date,
    out: dict[str, Any],
) -> dict[str, Any]:
    org_id, project_id = run["org_id"], run["project_id"]
    gate = out["gates"]
    if not candidate["domain"] or not candidate["name"]:
        return dropped(candidate, "invalid")
    if any(v["satisfied"] == "no" for v in candidate["verdicts"]):
        return dropped(candidate, "criterion_failed")
    hit = gates.keyword_hit(keyword_text(candidate), criteria["exclude_keywords"])
    gate["keyword"] = hit
    if hit:
        return dropped(candidate, "keyword")
    if await exclusion_queries.is_excluded(
        conn, org_id, candidate["domain"], candidate["name"]
    ):
        gate["exclusion"] = candidate["domain"]
        return dropped(candidate, "excluded")

    use_ch = get_settings().companies_house_api_key is not None
    site = await find_site_facts(
        candidate["domain"], need_linkedin=False, need_number=use_ch
    )
    if site is None:
        gate["site"] = {"loaded": False}
        return dropped(candidate, "site_not_loading")
    final = domain_from_url(site["home"]["url"]) or candidate["domain"]
    # The domain the homepage lands on is the company's; the one Exa gave
    # becomes a redirect alias (scarlet.io -> scarlet.cc is one company).
    redirect_from = candidate["domain"] if final != candidate["domain"] else None
    gate["site"] = {
        "loaded": True,
        "final_domain": final,
        "redirect_from": redirect_from,
    }
    if redirect_from and await exclusion_queries.is_excluded(
        conn, org_id, final, candidate["name"]
    ):
        gate["exclusion"] = final
        return dropped(candidate, "excluded")

    existing = await company_queries.find_company_by_domain(conn, org_id, final)
    name = normalise_name(candidate["name"])
    if final in seen["domains"] or (name and name in seen["names"]):
        gate["dedupe"] = "repeat_in_run"
        return dropped(candidate, "repeat")
    if existing and await company_queries.get_project_company(
        conn, org_id, project_id, existing["id"]
    ):
        gate["dedupe"] = "already_in_project"
        return dropped(candidate, "already_in_project")
    twin = project_names.get(name) if name else None
    if twin is not None and twin["domain"] != final:
        gate["dedupe"] = f"same_name_as {twin['domain']}"
        flag = gates.flag(
            "possible_duplicate",
            f"Exa also found {candidate['name']} at {final}",
            {"other_domain": final, "exa_item_id": candidate["exa_item_id"]},
            [site["home"]["url"]],
        )
        await company_queries.add_review_flags(
            conn, org_id, project_id, twin["id"], [flag]
        )
        return dropped(candidate, "possible_duplicate")
    seen["domains"][final] = candidate["exa_item_id"]
    if name:
        seen["names"][name] = candidate["exa_item_id"]

    evidence = [
        {
            "source_url": site["home"]["url"],
            "source_type": "website",
            "extract": site["home"]["extract"],
            "published_at": None,
        }
    ]
    number = None
    if use_ch and site["numbers"]:
        profile, outcomes = await verified_company_number(
            site["numbers"], candidate["name"], final, site.get("legal_names", [])
        )
        gate["companies_house"] = outcomes
        if profile:
            number = profile.company_number
            evidence.append(registry_evidence(profile, site["number_page_url"]))
    passing = {**candidate, "facts": kept}
    flags = gates.conflict_flags(
        passing, criteria, today, get_settings().exa_funding_recent_years
    )
    return {
        **passing,
        "outcome": "passed",
        "domain": final,
        "redirect_from": redirect_from,
        "existing": existing,
        "site": site,
        "companies_house_number": number,
        "flags": flags,
        "evidence": evidence,
    }
