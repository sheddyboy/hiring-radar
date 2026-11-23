"""An Exa Webset item as a plain discovery candidate. Pure: no I/O.

A candidate keeps Exa's profile (name, description, HQ, headcount) only for
checks and prompts; facts we may store come from enrichments, each with the
references Exa cites for it.
"""

from datetime import date
from typing import Any

from app.features.companies.domains import domain_from_url
from app.features.companies.evidence import parse_date
from app.integrations.exa.shapes import EnrichmentResult, WebsetItem

DESCRIPTION_CHARS = 500
REASONING_CHARS = 300


def enrichment_keys(webset: dict[str, Any]) -> dict[str, str]:
    # Enrichment id -> our key (from the metadata we created it with).
    return {
        e["id"]: (e.get("metadata") or {}).get("key", e["id"])
        for e in webset.get("enrichments") or []
    }


def fact_value(key: str, values: list[str]) -> Any:
    # Exa returns every result as strings; None when it says nothing usable.
    first = values[0].strip() if values and values[0] else ""
    if not first or first.lower() in {"unknown", "n/a", "none"}:
        return None
    if key == "funding_date":
        parsed = parse_date(first)
        return parsed.date() if parsed else None
    if key == "employees":
        digits = first.replace(",", "").split(".")[0]
        return int(digits) if digits.isdigit() and int(digits) > 0 else None
    if key == "operating_countries":
        return [c.strip() for c in ", ".join(values).split(",") if c.strip()] or None
    return first


def fact(key: str, result: EnrichmentResult) -> dict[str, Any] | None:
    if result.status != "completed" or not result.result:
        return None
    value = fact_value(key, result.result)
    if value is None:
        return None
    return {
        "value": value,
        "refs": [r.url for r in result.references],
        "reasoning": (result.reasoning or "")[:REASONING_CHARS],
    }


def parse_item(
    raw: dict[str, Any], keys: dict[str, str], checks: dict[str, str]
) -> dict[str, Any]:
    # keys: enrichment id -> key; checks: criterion description -> what it checks.
    item = WebsetItem.model_validate(raw)
    props = item.properties
    company = props.get("company") or {}
    hq = company.get("headquarters") or {}
    url = props.get("url") or ""
    facts: dict[str, dict[str, Any]] = {}
    for result in item.enrichments:
        key = keys.get(result.enrichment_id)
        found = fact(key, result) if key else None
        if key and found:
            facts[key] = found
    employees = company.get("employees")
    return {
        "exa_item_id": item.id,
        "name": (company.get("name") or "").strip(),
        "url": url,
        "domain": domain_from_url(url) if url else None,
        "description": (props.get("description") or "")[:DESCRIPTION_CHARS],
        "about": (company.get("about") or "")[:DESCRIPTION_CHARS],
        "profile": {
            "hq_country": hq.get("country"),
            "hq_city": hq.get("city"),
            "employees": employees if isinstance(employees, int) else None,
            "industry": company.get("industry"),
        },
        "verdicts": [
            {
                "criterion": e.criterion,
                "checks": checks.get(e.criterion, "other"),
                "satisfied": e.satisfied,
                "reasoning": e.reasoning[:REASONING_CHARS],
                "refs": [r.url for r in e.references],
            }
            for e in item.evaluations
        ],
        "facts": facts,
    }


def keyword_text(candidate: dict[str, Any]) -> str:
    # What exclusion keywords are matched against.
    parts = (
        candidate["name"],
        candidate["description"],
        candidate["about"],
        candidate["profile"].get("industry") or "",
    )
    return " ".join(p for p in parts if p)


def iso(value: Any) -> Any:
    # Dates as text, for JSON span outputs and flags.
    return value.isoformat() if isinstance(value, date) else value
