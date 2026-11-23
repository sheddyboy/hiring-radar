"""Fakes for the discovery handler: Exa over mock_http with the saved fixtures,
homepages, the LLM and an in-memory store, so a whole run needs no network
or database."""

import copy
import json
import re
from typing import Any
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.config import get_settings
from app.features.companies import queries
from app.features.companies.discovery import (
    checks,
    exa_search,
    handler,
    preview_queries,
)
from app.features.companies.discovery.shapes import (
    ExaPlan,
    FitScore,
    FitScoreList,
    PlannedCriterion,
    ScoredReason,
)
from app.features.companies.enrichment import queries as enrichment_queries
from app.features.exclusions import queries as exclusion_queries
from app.features.projects import queries as project_queries
from app.features.runs import queries as run_queries
from app.features.spend import queries as spend
from app.integrations import llm
from tests.conftest import load_fixture
from tests.fake_llm import fake_llm
from tests.features.discovery.exa_items import CRITERIA, KINDS, PROJECT

WEBSET = load_fixture("exa_webset_idle.json")
WEBSET_ID = WEBSET["id"]
SEARCH_ID = WEBSET["searches"][0]["id"]


def exa_plan() -> ExaPlan:
    return ExaPlan(
        query="UK healthtech scale-ups",
        criteria=[
            PlannedCriterion(description=c, checks=k)
            for c, k in zip(CRITERIA, KINDS, strict=True)
        ],
    )


def score_everyone(messages: list) -> FitScoreList:
    # 80 for every company, citing the first evidence URL it was given.
    text = messages[-1].content
    scores = []
    for block in text.split("\n\n"):
        domain = re.search(r"^Domain: (\S+)", block, re.M)
        url = re.search(r"Evidence URLs:\n- (\S+)", block)
        if domain:
            reason = ScoredReason(
                reason="Fits", evidence_url=url.group(1) if url else None
            )
            scores.append(FitScore(domain=domain.group(1), score=80, reasons=[reason]))
    return FitScoreList(scores=scores)


@pytest.fixture
def run_row() -> dict[str, Any]:
    return {
        "id": uuid4(),
        "org_id": uuid4(),
        "project_id": uuid4(),
        "kind": "discovery",
        "payload": {},
    }


@pytest.fixture
def world(monkeypatch, mock_http, run_row) -> dict[str, Any]:
    """Shared fake state; tests change it before calling handler.run."""
    settings = get_settings()
    monkeypatch.setattr(settings, "exa_api_key", SecretStr("exa-test-key"))
    monkeypatch.setattr(settings, "exa_poll_seconds", 0)
    monkeypatch.setattr(settings, "companies_house_api_key", None)
    w: dict[str, Any] = {
        "project": {
            "id": run_row["project_id"],
            "name": "Healthtech",
            "criteria": copy.deepcopy(PROJECT),
            "target_volume": 30,
            "exa_webset_id": None,
        },
        "month_spend": 0.0,
        "run_call": None,
        "calls": [],
        "finished": [],
        "imports_found": None,
        "exclusions": [],
        "project_companies": [],
        "companies": {},
        "links": {},
        "evidence": [],
        "sources": {},
        "aliases": [],
        "flags_added": [],
        "events": [],
        "queued_runs": [],
        "redirects": {},
        "no_site": set(),
        "replies": {"ExaPlan": exa_plan(), "FitScoreList": score_everyone},
        "llm_calls": [],
        "llm_names": [],
        "webset_polls": [load_fixture("exa_webset_running.json")],
        "create_status": 201,
        "previews": {},
    }
    monkeypatch.setattr(
        llm, "get_llm", fake_llm(w["replies"], w["llm_calls"], w["llm_names"])
    )

    def exa(request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if request.url.host == "uploads.exa.test":
            return httpx.Response(200)
        if path == "/websets/v0/imports" and method == "POST":
            return httpx.Response(201, json=load_fixture("exa_import_created.json"))
        if path.startswith("/websets/v0/imports/"):
            return httpx.Response(200, json=load_fixture("exa_import_completed.json"))
        if path == "/websets/v0/websets" and method == "POST":
            if w["create_status"] == 409:
                return httpx.Response(409, json={"error": "exists"})
            return httpx.Response(201, json=load_fixture("exa_webset_created.json"))
        if path.endswith("/searches") and method == "POST":
            created = load_fixture("exa_search_created.json")
            return httpx.Response(200, json={**created, "id": SEARCH_ID})
        if path.endswith("/cancel"):
            return httpx.Response(200, json={"id": SEARCH_ID, "status": "canceled"})
        if path.endswith("/items"):
            cursor = request.url.params.get("cursor")
            name = "exa_items_page2.json" if cursor else "exa_items_page1.json"
            return httpx.Response(200, json=load_fixture(name))
        if path.startswith("/websets/v0/websets/") and method == "GET":
            polls = w["webset_polls"]
            return httpx.Response(200, json=polls.pop(0) if polls else WEBSET)
        raise AssertionError(f"unexpected {method} {request.url}")

    w["requests"] = mock_http(exa)

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        w["events"].append(message)

    async def get_project(conn, org_id, project_id):
        return w["project"]

    async def update_project(conn, org_id, project_id, values, criteria_changed=False):
        w["project"].update(values)
        return w["project"]

    async def month_spend(conn, org_id, now):
        return w["month_spend"]

    async def monthly_cap(conn, org_id):
        return w.get("monthly_cap", 15.0)

    async def find_run_call(conn, org_id, run_id, kind):
        return w["run_call"]

    async def record_call(conn, org_id, **values):
        row = {"id": uuid4(), "cost_dollars": values["estimate_dollars"], **values}
        row.setdefault("dashboard_url", None)
        row["units"] = json.loads(json.dumps(values.get("units") or {}))
        w["calls"].append(row)
        return row

    async def finish_call(conn, org_id, call_id, **values):
        w["finished"].append(values)

    async def find_import(conn, org_id, project_id, content_hash, since):
        return w["imports_found"]

    async def list_exclusions(conn, org_id, kind=None, category=None):
        return w["exclusions"]

    async def is_excluded(conn, org_id, domain, name):
        return any(e["value"] == domain for e in w["exclusions"])

    async def list_project_companies(conn, org_id, project_id, status=None):
        return w["project_companies"]

    async def find_company_by_domain(conn, org_id, domain):
        return w["companies"].get(domain)

    async def get_project_company(conn, org_id, project_id, company_id):
        return w["links"].get(company_id)

    async def upsert_company(conn, org_id, values):
        existing = w["companies"].get(values["domain"])
        if existing:
            return existing, False
        company = {"id": uuid4(), **values}
        w["companies"][values["domain"]] = company
        return company, True

    async def add_alias(conn, org_id, company_id, alias_domain, kind):
        w["aliases"].append((alias_domain, kind))
        return True

    async def link_project_company(
        conn, org_id, project_id, company_id, added_by, *a, **kw
    ):
        if company_id in w["links"]:
            return False
        w["links"][company_id] = {"added_by": added_by, "args": a, **kw}
        return True

    async def add_review_flags(conn, org_id, project_id, company_id, flags):
        w["flags_added"].append((company_id, flags))

    async def add_evidence(conn, org_id, company_id, items):
        w["evidence"] += items
        return len(items)

    async def fill_company_fields(
        conn, org_id, company_id, values, sources, stamp, replace=None
    ):
        w["sources"][company_id] = sources

    async def create_run(conn, org_id, project_id, created_by, kind, payload):
        w["queued_runs"].append((kind, payload))
        return {"id": uuid4()}

    async def get_preview(conn, org_id, preview_id):
        row = w["previews"].get(preview_id)
        return row if row and row["org_id"] == org_id else None

    async def find_site_facts(domain, need_linkedin=True, need_number=True):
        if domain in w["no_site"]:
            return None
        final = w["redirects"].get(domain, domain)
        url = f"https://{final}/"
        return {
            "home": {"url": url, "extract": f"{final} home page"},
            "pages": [url],
            "linkedin_links": [],
            "numbers": [],
            "number_page_url": None,
            "careers_url": None,
            "legal_names": [],
        }

    for module in (handler, exa_search):
        monkeypatch.setattr(module, "emit_event", emit_event)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "update_project", update_project)
    monkeypatch.setattr(spend, "month_spend", month_spend)
    monkeypatch.setattr(spend, "monthly_cap", monthly_cap)
    monkeypatch.setattr(spend, "find_run_call", find_run_call)
    monkeypatch.setattr(spend, "record_call", record_call)
    monkeypatch.setattr(spend, "finish_call", finish_call)
    monkeypatch.setattr(spend, "find_import", find_import)
    monkeypatch.setattr(exclusion_queries, "list_exclusions", list_exclusions)
    monkeypatch.setattr(exclusion_queries, "is_excluded", is_excluded)
    monkeypatch.setattr(queries, "list_project_companies", list_project_companies)
    monkeypatch.setattr(queries, "find_company_by_domain", find_company_by_domain)
    monkeypatch.setattr(queries, "get_project_company", get_project_company)
    monkeypatch.setattr(queries, "upsert_company", upsert_company)
    monkeypatch.setattr(queries, "add_alias", add_alias)
    monkeypatch.setattr(queries, "link_project_company", link_project_company)
    monkeypatch.setattr(queries, "add_review_flags", add_review_flags)
    monkeypatch.setattr(queries, "add_evidence", add_evidence)
    monkeypatch.setattr(enrichment_queries, "fill_company_fields", fill_company_fields)
    monkeypatch.setattr(run_queries, "create_run", create_run)
    monkeypatch.setattr(checks, "find_site_facts", find_site_facts)
    monkeypatch.setattr(preview_queries, "get_preview", get_preview)
    return w
