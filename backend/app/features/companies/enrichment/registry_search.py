"""Find a company's Companies House record by name when its site prints no
company number (most do not: 13 of 22 and 17 of 27 in the spike).

A name search alone picked wrong companies in slice 16a, so a match needs
three things: exactly one active company whose name equals the company's (or
a legal name its site prints), a registered address in the company's HQ
town or postcode, and a profile that still verifies.
"""

import re
from typing import Any

import httpx

from app.features.companies.names import normalise_name
from app.integrations import companies_house
from app.integrations.companies_house import CompanyProfile, SearchItem
from app.tracing import chain_span, set_json_output

POSTCODE_RE = re.compile(r"\b([a-z]{1,2}\d[a-z\d]?)\s*\d[a-z]{2}\b")


def outward_code(text: str) -> str | None:
    # "EC1A 1AA" -> "ec1a": the part of a UK postcode that names the area.
    match = POSTCODE_RE.search(text.lower())
    return match.group(1) if match else None


def address_matches(item: SearchItem, hq: str) -> bool:
    # The registered locality is named in the HQ text, or both name the same
    # postcode area.
    hq_text = hq.lower()
    locality = (item.address.locality or "").strip().lower() if item.address else ""
    if locality and re.search(rf"\b{re.escape(locality)}\b", hq_text):
        return True
    ours = outward_code(hq_text)
    theirs = outward_code(item.address_snippet or "") or (
        outward_code(item.address.postal_code or "") if item.address else None
    )
    return bool(ours and theirs and ours == theirs)


def pick_registration(
    items: list[SearchItem], names: list[str], hq: str | None
) -> tuple[SearchItem | None, dict[str, Any]]:
    # Returns the one acceptable candidate (or None) and, for the trace, what
    # happened to each candidate whose name matched.
    wanted = {normalise_name(n) for n in names if normalise_name(n)}
    report: dict[str, Any] = {"names": sorted(wanted), "hq": hq, "candidates": {}}
    named = [i for i in items if normalise_name(i.title) in wanted]
    for item in named:
        report["candidates"][item.company_number] = item.company_status or "unknown"
    active = [i for i in named if i.company_status in (None, "active")]
    if not active:
        report["outcome"] = "no_active_name_match"
        return None, report
    if len(active) > 1:
        report["outcome"] = "several_name_matches"
        return None, report
    (item,) = active
    if not hq:
        report["outcome"] = "no_hq_to_compare"
        return None, report
    if not address_matches(item, hq):
        report["candidates"][item.company_number] = (
            f"address_mismatch: {item.address_snippet}"
        )
        report["outcome"] = "address_mismatch"
        return None, report
    report["outcome"] = "matched"
    return item, report


async def find_registration(
    name: str, legal_names: list[str], hq: str | None
) -> tuple[CompanyProfile | None, dict[str, Any]]:
    # Network: the search, then the matched company's profile.
    with chain_span("enrich.companies_house_search", name) as span:
        try:
            items = await companies_house.search_companies(name)
        except httpx.HTTPError as exc:
            report = {"outcome": "lookup_failed", "error": type(exc).__name__}
            set_json_output(span, report)
            return None, report
        item, report = pick_registration(items, [name, *legal_names], hq)
        profile = None
        if item is not None:
            profile = await companies_house.get_company(item.company_number)
            if profile is None or profile.company_status not in (None, "active"):
                report["outcome"] = "profile_not_active"
                profile = None
            else:
                report["number"] = profile.company_number
        set_json_output(span, report)
    return profile, report
