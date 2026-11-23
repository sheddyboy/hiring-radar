"""The 'research' run with Exa's Agent over mock_http and an in-memory store."""

import copy
import json
from typing import Any
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.projects import queries as project_queries
from app.features.research import handler, queries
from app.features.research.prompts import SYSTEM_PROMPT
from app.features.research.shapes import OUTPUT_SCHEMA
from app.features.spend import queries as spend
from tests.conftest import load_fixture

RUN = load_fixture("exa_agent_run.json")


@pytest.fixture
def run_row() -> dict[str, Any]:
    return {
        "id": uuid4(),
        "org_id": uuid4(),
        "project_id": uuid4(),
        "kind": "research",
        "payload": {},
    }


@pytest.fixture
def world(monkeypatch, mock_http, run_row) -> dict[str, Any]:
    settings = get_settings()
    monkeypatch.setattr(settings, "exa_api_key", SecretStr("exa-test-key"))
    monkeypatch.setattr(settings, "exa_poll_seconds", 0)
    company = {"id": uuid4(), "name": "Acme Pay", "domain": "acmepay.co.uk"}
    org, project_id = run_row["org_id"], run_row["project_id"]
    run_row["payload"] = {"company_id": str(company["id"])}
    w: dict[str, Any] = {
        "company": company,
        "linked": True,
        "project": {
            "id": run_row["project_id"],
            "criteria": {
                "description": "UK fintech scale-ups",
                "target_roles": ["CFO", "CTO"],
            },
        },
        "month_spend": 0.0,
        "monthly_cap": 15.0,
        "final": copy.deepcopy(RUN),
        "calls": [],
        "finished": [],
        "saved": [],
        "events": [],
    }

    async def get_project(conn, org_id, wanted):
        ours = (org_id, wanted) == (org, project_id)
        return w["project"] if ours else None

    async def get_project_company(conn, org_id, project_id, company_id):
        ours = org_id == org and company_id == company["id"]
        return {"status": "new"} if ours and w["linked"] else None

    async def get_company(conn, org_id, company_id):
        ours = org_id == org and company_id == company["id"]
        return company if ours else None

    async def month_spend(conn, org_id, now):
        return w["month_spend"]

    async def monthly_cap(conn, org_id):
        return w["monthly_cap"]

    async def record_call(conn, org_id, **values):
        w["calls"].append(values)
        return {"id": uuid4()}

    async def finish_call(conn, org_id, call_id, **values):
        w["finished"].append(values)

    async def save_research(conn, org_id, values):
        w["saved"].append({"org_id": org_id, **values})
        return values

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        w["events"].append(message)

    def exa(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/agent/runs":
            return httpx.Response(200, json={**RUN, "status": "queued", "output": None})
        if request.url.path.endswith("/cancel"):
            return httpx.Response(
                200, json={**RUN, "status": "cancelled", "output": None}
            )
        return httpx.Response(200, json=w["final"])

    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(company_queries, "get_project_company", get_project_company)
    monkeypatch.setattr(company_queries, "get_company", get_company)
    monkeypatch.setattr(spend, "month_spend", month_spend)
    monkeypatch.setattr(spend, "monthly_cap", monthly_cap)
    monkeypatch.setattr(spend, "record_call", record_call)
    monkeypatch.setattr(spend, "finish_call", finish_call)
    monkeypatch.setattr(queries, "save_research", save_research)
    monkeypatch.setattr(handler, "emit_event", emit_event)
    w["requests"] = mock_http(exa)
    return w


async def test_saves_checked_notes_and_records_cost(world, run_row) -> None:
    stats = await handler.run(None, run_row)

    create = world["requests"][0]
    body = json.loads(create.content)
    assert body["effort"] == "medium"
    assert body["budget"] == {"maxCostDollars": 1}
    assert "Acme Pay (acmepay.co.uk)" in body["query"]
    assert "CFO, CTO" in body["query"]
    assert "Never use LinkedIn" in body["systemPrompt"]
    schema = body["outputSchema"]["properties"]
    # No contact fields can come back.
    assert not {"email", "emails", "phone", "phone_numbers"} & set(schema)

    [saved] = world["saved"]
    assert saved["org_id"] == run_row["org_id"]
    assert saved["company_id"] == world["company"]["id"]
    assert (saved["project_id"], saved["run_id"]) == (
        run_row["project_id"],
        run_row["id"],
    )
    notes = saved["notes"]
    # Crunchbase, a mailto link and LinkedIn are dropped; sourced items stay.
    assert [f["round"] for f in notes["funding"]] == ["Series C"]
    assert [d["summary"] for d in notes["recent_developments"]] == [
        "Opened an office in Dublin"
    ]
    # Roles only: the name the agent added anyway is not stored.
    assert notes["leadership_changes"] == [
        {
            "role": "Chief Financial Officer",
            "change": "joined",
            "date": "2026-01",
            "url": "https://acmepay.co.uk/news/new-cfo",
        }
    ]
    assert saved["summary"].startswith("Acme Pay builds payment APIs")
    assert [s["url"] for s in saved["sources"]] == [
        "https://acmepay.co.uk/news/series-c",
        "https://acmepay.co.uk/news/new-cfo",
    ]
    assert saved["sources"][0] == {
        "url": "https://acmepay.co.uk/news/series-c",
        "title": "Acme Pay raises Series C",
        "field": "funding",
    }
    assert (saved["cost_dollars"], saved["cost_source"]) == (0.1, "exa")

    assert stats["items"] == 4
    assert (stats["dropped_items"], stats["sources"], stats["dropped_sources"]) == (
        3,
        2,
        2,
    )
    assert stats["exa_stop_reason"] == "schema_satisfied"
    assert stats["stop_reason"] == "completed"

    [call] = world["calls"]
    assert call["kind"] == "agent"
    assert call["exa_id"] == RUN["id"]
    assert call["estimate_dollars"] == pytest.approx(0.10)
    assert call["run_id"] == run_row["id"]
    [finished] = world["finished"]
    assert finished["status"] == "completed"
    assert finished["cost_dollars"] == pytest.approx(0.1)
    assert finished["units"] == {
        "agentComputeUnits": 0.4,
        "searches": 12,
        "cost_agent_compute": 0.04,
        "cost_search": 0.06,
    }


async def test_effort_sets_the_estimate(world, run_row, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "exa_agent_effort", "high")
    world["final"]["costDollars"] = None
    stats = await handler.run(None, run_row)

    assert json.loads(world["requests"][0].content)["effort"] == "high"
    assert world["calls"][0]["estimate_dollars"] == pytest.approx(0.5)
    assert (stats["exa_cost_dollars"], stats["exa_cost_source"]) == (0.5, "estimate")


async def test_monthly_cap_stops_before_exa(world, run_row) -> None:
    world["month_spend"] = 14.95
    stats = await handler.run(None, run_row)

    assert stats["stop_reason"] == "monthly_budget"
    assert world["requests"] == []
    assert world["calls"] == [] and world["saved"] == []
    assert any("$14.95 of $15.00" in e for e in world["events"])


@pytest.mark.parametrize("change", ["unlinked", "other_org", "bad_id", "no_id"])
async def test_company_must_be_in_the_project(world, run_row, change) -> None:
    if change == "unlinked":
        world["linked"] = False
    elif change == "other_org":
        run_row["org_id"] = uuid4()
    elif change == "bad_id":
        run_row["payload"] = {"company_id": "nope"}
    else:
        run_row["payload"] = {}
    with pytest.raises(ValueError):
        await handler.run(None, run_row)
    assert world["requests"] == []


async def test_failed_agent_run_fails_and_keeps_its_cost(world, run_row) -> None:
    world["final"] = {
        **RUN,
        "status": "failed",
        "stopReason": "error",
        "output": None,
        "error": {"type": "SERVER_ERROR", "code": "TIMEOUT", "message": "Timed out"},
    }
    with pytest.raises(RuntimeError, match="Exa research failed: Timed out"):
        await handler.run(None, run_row)
    assert world["saved"] == []
    [finished] = world["finished"]
    assert finished["status"] == "failed"


async def test_slow_agent_run_is_cancelled(world, run_row, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "exa_max_wait_seconds", -1)
    world["final"] = {**RUN, "status": "running", "output": None}
    with pytest.raises(RuntimeError, match="took too long"):
        await handler.run(None, run_row)
    assert world["requests"][-1].url.path.endswith("/cancel")
    assert world["finished"][0]["status"] == "cancelled"


async def test_notes_trace_to_phoenix_not_logs(world, run_row, spans, caplog) -> None:
    await handler.run(None, run_row)

    research = next(
        s for s in spans.get_finished_spans() if s.name == "research.company"
    )
    output = research.attributes["output.value"]
    assert "Acme Pay builds" in output
    assert "Acme Pay builds" not in caplog.text
    # The name the agent added never reaches the trace or the logs.
    assert "Sam Example" not in output
    assert "Sam Example" not in caplog.text


def test_schema_and_prompt_ask_for_roles_only() -> None:
    item = OUTPUT_SCHEMA["properties"]["leadership_changes"]["items"]
    assert "name" not in item["properties"]
    assert "name" not in item["required"]
    assert "Never name people" in SYSTEM_PROMPT
