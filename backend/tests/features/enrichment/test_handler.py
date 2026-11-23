from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from app.features.companies import queries as company_queries
from app.features.companies.enrichment import handler, queries
from app.features.projects import queries as project_queries
from tests.features.enrichment.conftest import company


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch, world) -> dict[str, Any]:
    s: dict[str, Any] = {
        "companies": [
            company(),
            company(name="Fernleaf", domain="fernleaf.example.com"),
        ],
        "listed": [],
        "filled": [],
        "evidence": [],
        "events": [],
        "project": {"id": uuid4(), "criteria": {"description": "UK fintech"}},
        "replaced": [],
        "aliases": {},
        "flags": [],
    }

    async def get_project(conn, org_id, project_id):
        return s["project"]

    async def list_companies_to_enrich(conn, org_id, project_id, ids, before, limit):
        s["listed"].append({"ids": ids, "before": before, "limit": limit})
        return s["companies"]

    async def fill_company_fields(
        conn, org_id, company_id, values, sources, stamp, replace=None
    ):
        s["filled"].append((company_id, values, sources, stamp))
        s["replaced"].append(replace)

    async def list_aliases(conn, org_id, company_id):
        return s["aliases"].get(company_id, [])

    async def add_evidence(conn, org_id, company_id, items):
        s["evidence"].extend(items)
        return len(items)

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        s["events"].append((kind, message, data))

    async def add_review_flags(conn, org_id, project_id, company_id, flags):
        s["flags"].append((company_id, flags))

    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(queries, "list_companies_to_enrich", list_companies_to_enrich)
    monkeypatch.setattr(queries, "fill_company_fields", fill_company_fields)
    monkeypatch.setattr(company_queries, "add_evidence", add_evidence)
    monkeypatch.setattr(company_queries, "list_aliases", list_aliases)
    monkeypatch.setattr(company_queries, "add_review_flags", add_review_flags)
    monkeypatch.setattr(handler, "emit_event", emit_event)
    return s


def run_row(**payload: Any) -> dict[str, Any]:
    return {"id": uuid4(), "org_id": uuid4(), "project_id": uuid4(), "payload": payload}


async def test_run_enriches_and_counts(store) -> None:
    stats = await handler.run(None, run_row())
    assert stats["companies"] == 2
    # Both read the same fake site, so both get a LinkedIn page.
    assert stats["linkedin_url"] == 2
    # The verified Companies House number is passed as a replacement.
    assert {"companies_house_number": "12345678"} in store["replaced"]
    assert stats["enriched"] == 2
    assert set(handler.STATS) == set(stats)
    assert len(store["filled"]) == 2
    assert all(stamp for *_, stamp in store["filled"])
    [listed] = store["listed"]
    assert listed["ids"] is None
    assert listed["before"] < datetime.now(UTC)
    # Events carry counts, never company text.
    assert [m for _, m, _ in store["events"]][-1] == "Enriched 2 of 2 companies"


async def test_named_companies_are_passed_through(store) -> None:
    ids = [str(uuid4())]
    await handler.run(None, run_row(company_ids=ids))
    assert [str(i) for i in store["listed"][0]["ids"]] == ids


@pytest.mark.parametrize("ids", ["abc", ["not-a-uuid"]])
async def test_bad_payload_fails(store, ids) -> None:
    with pytest.raises(ValueError, match="company_ids"):
        await handler.run(None, run_row(company_ids=ids))


async def test_missing_project_fails(store) -> None:
    store["project"] = None
    with pytest.raises(ValueError, match="Project not found"):
        await handler.run(None, run_row())
