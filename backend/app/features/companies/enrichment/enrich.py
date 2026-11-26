"""Finds sourced values for a company's blank fields from its own website:
LinkedIn page, company number, size, funding and operating geographies.
Network only, no database, so many companies can be gathered at once while
the handler writes one at a time.

- LinkedIn and the Companies House number come from the site's own pages;
  the number must be an active company of the same name at Companies House.
- Funding, headcount and geographies come from the site's pages through one
  LLM call; each fact must quote its page, or it is dropped.
- What the site leaves blank is asked of Exa next (exa_facts.py), and the
  company number by name at Companies House (registry_search.py).

Each company gets one "enrich.company" span whose output says what was
filled (and from where), what stayed empty and why, and what was dropped."""

import logging
from typing import Any

from app.config import get_settings
from app.features.companies.enrichment import prompts
from app.features.companies.enrichment.facts import apply_facts
from app.features.companies.enrichment.shapes import EnrichmentFacts
from app.features.companies.enrichment.site_pages import read_site
from app.features.companies.enrichment.size import band_from_accounts
from app.features.companies.website import (
    page_key,
    pick_linkedin,
    registry_evidence,
    verified_company_number,
)
from app.integrations.companies_house import CompanyProfile
from app.integrations.llm import call_llm
from app.tracing import chain_span, set_json_output

logger = logging.getLogger(__name__)

FIELDS = ("linkedin_url", "size_band", "funding", "operating_geographies", "sector")
# The column that shows a wanted field was filled.
FILLED_BY = {"funding": "funding_note"}
# search_failures counts Companies House lookups that failed, so the company
# is tried again on the next run.
COUNTS = (
    "search_failures",
    "dropped",
    "llm_calls",
    "input_tokens",
    "output_tokens",
)


def wanted_fields(company: dict[str, Any]) -> set[str]:
    want = set()
    for field in ("linkedin_url", "size_band", "operating_geographies", "sector"):
        if not company.get(field):
            want.add(field)
    if not (company.get("funding_note") or company.get("funding_stage")):
        want.add("funding")
    return want


def check_number(company: dict[str, Any]) -> bool:
    # Numbers stored before slice 16a came from a name search and may be wrong,
    # so check the site until enrichment has verified one.
    if get_settings().companies_house_api_key is None:
        return False
    return "companies_house_number" not in (company.get("field_sources") or {})


def site_sources(site: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    # The homepage (head plus its main text) and each page read on the site.
    if site is None:
        return {}
    home = site["home"]
    sources = {
        home["url"]: {
            "url": home["url"],
            "type": "website",
            "text": ". ".join(p for p in (home["extract"], home.get("text")) if p),
        }
    }
    for page in site.get("texts", []):
        if page_key(page["url"]) not in {page_key(url) for url in sources}:
            sources[page["url"]] = {
                "url": page["url"],
                "type": "website",
                "text": page["text"],
            }
    return sources


async def registry_facts(
    company: dict[str, Any], site: dict[str, Any], want: set[str], found: dict
) -> None:
    # Verify the number the site prints; it replaces a stored number that
    # differs (stored numbers only ever came from discovery). Size comes from
    # the verified company's accounts.
    stored = company.get("companies_house_number")
    profile, outcomes = await verified_company_number(
        site["numbers"], company["name"], company["domain"], site["legal_names"]
    )
    found["counts"]["search_failures"] += sum(
        1 for outcome in outcomes.values() if outcome == "lookup_failed"
    )
    report: dict[str, Any] = {
        "site_numbers": outcomes,
        "stored": stored,
        "verified": profile.company_number if profile else None,
        "replaced": False,
        "accounts": None,
    }
    found["report"]["companies_house"] = report
    if profile is None:
        return
    apply_registration(company, profile, site["number_page_url"], want, found, report)


def apply_registration(
    company: dict[str, Any],
    profile: CompanyProfile,
    page: str,
    want: set[str],
    found: dict,
    report: dict[str, Any],
) -> None:
    # A verified Companies House record: its number (replacing a stored one
    # that differs), evidence, and size from its accounts. page is where the
    # match came from: the site page that printed the number, or the registry.
    stored = company.get("companies_house_number")
    if profile.company_number != stored:
        found["replace"]["companies_house_number"] = profile.company_number
        report["replaced"] = stored is not None
    found["sources"]["companies_house_number"] = page
    evidence = registry_evidence(profile, page)
    last = profile.accounts.last_accounts if profile.accounts else None
    report["accounts"] = last.type if last else None
    if "size_band" in want:
        band = band_from_accounts(last.type if last else None)
        if band:
            found["values"]["size_band"] = band
            found["sources"]["size_band"] = evidence["source_url"]
            found["report"]["size_source"] = "companies_house"
            evidence["extract"] += f", last accounts filed as {last.type}"
            if last.made_up_to:
                evidence["extract"] += f" made up to {last.made_up_to}"
    found["evidence"].append(evidence)


def linkedin_fact(company: dict[str, Any], site: dict[str, Any], found: dict) -> None:
    picked = pick_linkedin(site["linkedin_links"], company["name"], company["domain"])
    found["report"]["website"]["picked"] = picked
    if picked is None:
        return
    page = site["linkedin_page_url"]
    found["values"]["linkedin_url"] = picked
    found["sources"]["linkedin_url"] = page
    found["evidence"].append(
        {
            "source_url": page,
            "source_type": "website",
            "extract": f"Links to its LinkedIn page {picked}",
            "published_at": None,
        }
    )


def empty_reasons(
    want: set[str], found: dict[str, Any], site_loaded: bool, llm_note: str | None
) -> dict[str, str]:
    # Why each wanted field is still empty. A dropped fact beats "not found".
    dropped = {d["fact"].split(":")[0] for d in found["report"]["dropped"]}
    fact_of = {"size_band": "headcount", "operating_geographies": "geography"}
    reasons = {}
    for field in sorted(want):
        if FILLED_BY.get(field, field) in found["values"]:
            continue
        if field == "linkedin_url":
            reasons[field] = (
                "linkedin_not_on_site" if site_loaded else "site_did_not_load"
            )
        elif fact_of.get(field, field) in dropped:
            reasons[field] = "dropped"
        else:
            reasons[field] = llm_note or "not_in_sources"
    return reasons


async def gather_company(
    company: dict[str, Any],
) -> dict[str, Any]:
    # Returns {company, values, replace, sources, evidence, counts, report,
    # complete}. values only ever holds fields that are blank on the company;
    # replace holds the verified Companies House number when it differs.
    name, domain = company["name"], company["domain"]
    want = wanted_fields(company)
    with chain_span("enrich.company", f"{name} ({domain})") as span:
        span.set_attribute("company.id", str(company["id"]))
        span.set_attribute("company.domain", domain)
        span.set_attribute("enrich.wanted", sorted(want))
        found = await gather(company, want)
        set_json_output(span, found["report"])
    return found


async def gather(company: dict[str, Any], want: set[str]) -> dict[str, Any]:
    name, domain = company["name"], company["domain"]
    found: dict[str, Any] = {
        "company": company,
        "values": {},
        "replace": {},
        "sources": {},
        "evidence": [],
        "counts": dict.fromkeys(COUNTS, 0),
        "report": {
            "already_set": [f for f in FIELDS if f not in want],
            "filled": {},
            "empty": {},
            "dropped": [],
            "website": {
                "loaded": False,
                "pages": [],
                "linkedin_links": [],
                "picked": None,
                "site_pages": [],
            },
            "companies_house": None,
            "size_source": None,
            "sources_sent": 0,
            "complete": True,
        },
    }
    report = found["report"]
    numbers = check_number(company)
    site = None
    if want or numbers:
        site = await read_site(company, want, numbers, found)
    found["legal_names"] = site["legal_names"] if site else []
    found["want"] = want
    if site is not None:
        report["website"].update(
            loaded=True, pages=site["pages"], linkedin_links=site["linkedin_links"]
        )
        if "linkedin_url" in want:
            linkedin_fact(company, site, found)
        if numbers and site["numbers"]:
            await registry_facts(company, site, want, found)
        elif numbers:
            report["companies_house"] = {
                "site_numbers": {},
                "stored": company.get("companies_house_number"),
            }

    llm_want = want - {"linkedin_url"}
    if "size_band" in found["values"]:
        llm_want.discard("size_band")
    sources = site_sources(site)
    llm_note = None
    if llm_want and not sources:
        llm_note = "no_sources"
    elif llm_want:
        report["sources_sent"] = len(sources)
        messages = prompts.enrich_company(name, domain, list(sources.values()))
        facts, usage = await call_llm(
            "enrich_company", "fast", EnrichmentFacts, messages
        )
        for key, value in usage.items():
            found["counts"][key] += value
        if facts:
            apply_facts(facts, llm_want, sources, found)
        else:
            llm_note = "llm_no_reply"

    # Belt and braces: never offer a value for a field that is already set.
    found["values"] = {
        k: v for k, v in found["values"].items() if company.get(k) is None
    }
    # A verified number keeps its source even when it equals the stored one,
    # so later runs know it was checked.
    found["sources"] = {
        k: v
        for k, v in found["sources"].items()
        if k in found["values"] or k == "companies_house_number"
    }
    found["counts"]["dropped"] = len(report["dropped"])
    # A failed lookup, or a site that did not load when we needed it, means
    # try again next run rather than wait out the retry window.
    site_failed = site is None and bool(want or numbers)
    found["complete"] = found["counts"]["search_failures"] == 0 and not site_failed
    report["filled"] = dict(found["sources"])
    report["empty"] = empty_reasons(want, found, site is not None, llm_note)
    report["complete"] = found["complete"]
    return found
