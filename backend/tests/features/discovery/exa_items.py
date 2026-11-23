"""Exa fixture items parsed the way the discovery handler parses them."""

from typing import Any

from app.features.companies.discovery.items import enrichment_keys, parse_item
from tests.conftest import load_fixture

WEBSET = load_fixture("exa_webset_idle.json")
CRITERIA = [c["description"] for c in WEBSET["searches"][0]["criteria"]]
# The spike's healthtech criteria, in order: HQ, sector, funding, size, ownership.
KINDS = ["hq", "sector", "funding", "size", "ownership"]
CHECKS = dict(zip(CRITERIA, KINDS, strict=True))
PROJECT = {
    "description": "UK healthtech scale-ups",
    "locations": ["UK"],
    "funding_stages": ["Series A to C"],
    "company_sizes": ["50-500"],
    "exclude_keywords": ["pharma", "biotech"],
}


def raw_items() -> list[dict[str, Any]]:
    return (
        load_fixture("exa_items_page1.json")["data"]
        + load_fixture("exa_items_page2.json")["data"]
    )


def candidates() -> dict[str, dict[str, Any]]:
    keys = enrichment_keys(WEBSET)
    parsed = [parse_item(i, keys, CHECKS) for i in raw_items()]
    return {c["name"]: c for c in parsed}
