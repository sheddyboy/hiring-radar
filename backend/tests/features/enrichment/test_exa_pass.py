"""The enrich run's Exa and Companies House name passes, on fixtures."""

import copy
import json
from typing import Any
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.companies.enrichment import exa_facts, handler, queries
from app.features.projects import queries as project_queries
from app.features.spend import queries as spend
from tests.conftest import load_fixture
from tests.features.enrichment.conftest import company, site

WEBSET = load_fixture("exa_webset_idle.json")


def import_items() -> list[dict[str, Any]]:
    # The fixture items as an import-built webset returns them.
    items = (
        load_fixture("exa_items_page1.json")["data"]
        + load_fixture("exa_items_page2.json")["data"]
    )
    for item in items:
        item["source"] = "import"
        item["sourceEntityId"] = item["properties"]["url"]
        item["evaluations"] = []
    return items


@pytest.fixture
def exa_world(monkeypatch, mock_http, world) -> dict[str, Any]:
    settings = get_settings()
    monkeypatch.setattr(settings, "exa_api_key", SecretStr("exa-test-key"))
    monkeypatch.setattr(settings, "exa_poll_seconds", 0)
    # No company number printed on the site, so the name search can run.
    world["site"] = site(numbers=[])
    s: dict[str, Any] = {
        "companies": [
            company(name="Numan", domain="numan.com"),
            company(name="Hexarad", domain="hexarad.com", hq_location="London, UK"),
        ],
        "criteria": {"description": "UK healthtech", "locations": ["UK"]},
        "month_spend": 0.0,
        "calls": [],
        "finished": [],
        "filled": {},
        "replaced": {},
        "evidence": [],
        "flags": {},
        "events": [],
    }

    def exa(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "uploads.exa.test":
            return httpx.Response(200)
        if path == "/websets/v0/imports":
            return httpx.Response(201, json=load_fixture("exa_import_created.json"))
        if path.startswith("/websets/v0/imports/"):
            return httpx.Response(200, json=load_fixture("exa_import_completed.json"))
        if path == "/websets/v0/websets" and request.method == "POST":
            body = json.loads(request.content)
            s["webset_body"] = body
            return httpx.Response(201, json={**WEBSET, "status": "running"})
        if path.endswith("/items"):
            return httpx.Response(200, json={"data": import_items(), "hasMore": False})
        if path.startswith("/websets/v0/websets/"):
            return httpx.Response(200, json=WEBSET)
        raise AssertionError(f"unexpected {request.method} {request.url}")

    s["requests"] = mock_http(exa)

    async def get_project(conn, org_id, project_id):
        return {"id": project_id, "criteria": s["criteria"]}

    async def list_companies_to_enrich(conn, org_id, project_id, ids, before, limit):
        return s["companies"]

    async def fill_company_fields(
        conn, org_id, company_id, values, sources, stamp, replace=None
    ):
        s["filled"][company_id] = (values, sources)
        s["replaced"][company_id] = replace

    async def add_evidence(conn, org_id, company_id, items):
        s["evidence"].extend(items)
        return len(items)

    async def list_aliases(conn, org_id, company_id):
        return []

    async def add_review_flags(conn, org_id, project_id, company_id, flags):
        s["flags"][company_id] = flags

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        s["events"].append(message)

    async def month_spend(conn, org_id, now):
        return s["month_spend"]

    async def monthly_cap(conn, org_id):
        return s.get("monthly_cap", 15.0)

    async def record_call(conn, org_id, **values):
        row = {"id": uuid4(), "cost_dollars": values["estimate_dollars"], **values}
        s["calls"].append(row)
        return row

    async def finish_call(conn, org_id, call_id, **values):
        s["finished"].append(values)

    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(queries, "list_companies_to_enrich", list_companies_to_enrich)
    monkeypatch.setattr(queries, "fill_company_fields", fill_company_fields)
    monkeypatch.setattr(company_queries, "add_evidence", add_evidence)
    monkeypatch.setattr(company_queries, "list_aliases", list_aliases)
    monkeypatch.setattr(company_queries, "add_review_flags", add_review_flags)
    monkeypatch.setattr(handler, "emit_event", emit_event)
    monkeypatch.setattr(spend, "month_spend", month_spend)
    monkeypatch.setattr(spend, "monthly_cap", monthly_cap)
    monkeypatch.setattr(spend, "record_call", record_call)
    monkeypatch.setattr(spend, "finish_call", finish_call)
    s["world"] = world
    return s


def run_row() -> dict[str, Any]:
    return {"id": uuid4(), "org_id": uuid4(), "project_id": uuid4(), "payload": {}}


def filled(s: dict, name: str) -> tuple[dict, dict]:
    target = next(c for c in s["companies"] if c["name"] == name)
    return s["filled"][target["id"]]


async def test_exa_fills_what_the_site_left_blank(exa_world) -> None:
    stats = await handler.run(None, run_row())

    assert stats["exa_companies"] == 2
    assert stats["exa_matched"] == 2
    values, sources = filled(exa_world, "Numan")
    assert values["funding_stage"] == "Series B"
    assert values["size_band"] == "201-500 employees"
    assert values["operating_geographies"]
    assert sources["funding_stage"].startswith("https://")
    body = exa_world["webset_body"]
    assert body["import"] == [{"source": "import", "id": "import_test_01"}]
    assert "search" not in body
    keys = {e["metadata"]["key"] for e in body["enrichments"]}
    assert keys == {
        "employees",
        "funding_stage",
        "funding_date",
        "ownership",
        "operating_countries",
        "hq_city",
        "hq_country",
    }
    # Hexarad already has an HQ, so Exa is not asked to replace it.
    hexarad_values, _ = filled(exa_world, "Hexarad")
    assert "hq_location" not in hexarad_values
    kinds = [c["kind"] for c in exa_world["calls"]]
    assert kinds == ["import", "enrich_webset"]
    assert exa_world["calls"][1]["estimate_dollars"] == pytest.approx(0.14)


async def test_companies_found_by_discovery_skip_exa(exa_world) -> None:
    for c in exa_world["companies"]:
        c["exa_item_id"] = "witem_1"
    stats = await handler.run(None, run_row())
    assert stats["exa_companies"] == 0
    assert not [r for r in exa_world["requests"] if r.url.host == "api.exa.ai"]


async def test_exa_waits_when_the_budget_is_spent(exa_world) -> None:
    exa_world["month_spend"] = 15.0
    stats = await handler.run(None, run_row())
    assert stats["exa_skipped_budget"] == 2
    assert not exa_world["requests"]
    assert any("Exa budget reached" in e for e in exa_world["events"])


async def test_only_what_the_budget_allows_goes_to_exa(exa_world) -> None:
    exa_world["month_spend"] = 14.9  # $0.10 left: one company at $0.07
    stats = await handler.run(None, run_row())
    assert stats["exa_companies"] == 1
    assert stats["exa_skipped_budget"] == 1


async def test_conflicting_facts_become_flags(exa_world) -> None:
    # Micrima's profile puts its HQ in the US: a conflict for a UK project.
    exa_world["companies"] = [company(name="Micrima", domain="micrima.com")]
    await handler.run(None, run_row())

    (flags,) = exa_world["flags"].values()
    assert "hq_conflict" in [f["code"] for f in flags]
    values, _ = filled(exa_world, "Micrima")
    assert "hq_location" not in values


async def test_companies_house_match_by_name_and_address(exa_world) -> None:
    world = exa_world["world"]
    world["ch_search"] = [
        {
            "company_number": "12345678",
            "title": "HEXARAD LIMITED",
            "company_status": "active",
            "address": {"locality": "London", "postal_code": "EC1A 1AA"},
        }
    ]
    stats = await handler.run(None, run_row())

    assert stats["companies_house_by_name"] >= 1
    hexarad = next(c for c in exa_world["companies"] if c["name"] == "Hexarad")
    assert exa_world["replaced"][hexarad["id"]] == {
        "companies_house_number": "12345678"
    }
    assert any(
        "matched by name and registered address" in e["extract"]
        for e in exa_world["evidence"]
        if e["source_type"] == "companies_house"
    )


async def test_no_registration_match_is_not_flagged(exa_world) -> None:
    # Brands often trade under another registered name, so no match is not
    # evidence the company is not UK-registered.
    exa_world["companies"] = [
        company(name="Leanpay", domain="leanpay.com", hq_location="London, UK")
    ]
    await handler.run(None, run_row())
    assert all(
        f["code"] != "no_uk_registration_match"
        for flags in exa_world["flags"].values()
        for f in flags
    )


def test_exa_wanted() -> None:
    blank = company()
    assert exa_facts.exa_wanted(blank, {}) == {
        "size_band",
        "funding",
        "operating_geographies",
        "hq_location",
    }
    assert exa_facts.exa_wanted(blank, {"size_band": "x", "funding_note": "y"}) == {
        "operating_geographies",
        "hq_location",
    }
    assert exa_facts.exa_wanted({**blank, "exa_item_id": "witem"}, {}) == set()
    done = copy.deepcopy(blank) | {
        "size_band": "a",
        "funding_stage": "b",
        "operating_geographies": ["c"],
        "hq_location": "d",
    }
    assert exa_facts.exa_wanted(done, {}) == set()
