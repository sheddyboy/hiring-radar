import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from httpx import AsyncClient
from pydantic import SecretStr

from app import auth
from app.config import get_settings
from app.features.companies.discovery import preview, preview_queries
from app.features.spend import queries as spend
from app.integrations import llm
from tests.conftest import load_fixture
from tests.fake_llm import fake_llm
from tests.features.discovery.conftest import exa_plan
from tests.features.discovery.exa_items import PROJECT
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

PROJECT_ID = uuid4()


@pytest.fixture
def world(monkeypatch, mock_http) -> dict:
    settings = get_settings()
    monkeypatch.setattr(settings, "exa_api_key", SecretStr("exa-test-key"))
    uid = uuid4()
    w: dict = {
        "uid": uid,
        "profile": {
            "id": uid,
            "org_id": uuid4(),
            "full_name": "Test User",
            "role": "consultant",
            "org_name": "Demo Search Partners",
        },
        "can_edit": True,
        "month_spend": 0.0,
        "monthly_cap": 15.0,
        "calls": [],
        "finished": [],
        "replies": {"ExaPlan": exa_plan()},
        "llm_calls": [],
        "exa_status": 200,
        "saved": [],
        "preview_id": uuid4(),
        "cleared": [],
    }

    async def get_profile(conn, user_id):
        return w["profile"] if user_id == uid else None

    async def load_editable(conn, user, project_id):
        if not w["can_edit"]:
            raise preview.HTTPException(403, "You cannot edit this project")
        return {"id": project_id, "criteria": PROJECT}, []

    async def month_spend(conn, org_id, now):
        return w["month_spend"]

    async def monthly_cap(conn, org_id):
        return w["monthly_cap"]

    async def record_call(conn, org_id, **values):
        w["calls"].append({"org_id": org_id, **values})
        return {"id": uuid4()}

    async def finish_call(conn, org_id, call_id, **values):
        w["finished"].append(values)

    async def save_preview(conn, org_id, project_id, created_by, criteria, plan):
        w["saved"].append(
            {
                "org_id": org_id,
                "project_id": project_id,
                "created_by": created_by,
                "criteria": criteria,
                "plan": plan,
            }
        )
        return w["preview_id"]

    async def delete_expired(conn, org_id, project_id, before):
        w["cleared"].append(
            {"org_id": org_id, "project_id": project_id, "before": before}
        )
        return 2

    def exa(request: httpx.Request) -> httpx.Response:
        if w["exa_status"] == 422:
            return httpx.Response(422, json=load_fixture("exa_preview_422.json"))
        body = load_fixture("exa_preview.json")
        if w.get("twice"):
            body["items"] = body["items"] * 2
        if w.get("cost") is not None:
            body["costDollars"] = {"total": w["cost"]}
        return httpx.Response(200, json=body)

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(preview, "load_editable", load_editable)
    monkeypatch.setattr(spend, "month_spend", month_spend)
    monkeypatch.setattr(spend, "monthly_cap", monthly_cap)
    monkeypatch.setattr(spend, "record_call", record_call)
    monkeypatch.setattr(spend, "finish_call", finish_call)
    monkeypatch.setattr(preview_queries, "save_preview", save_preview)
    monkeypatch.setattr(preview_queries, "delete_expired", delete_expired)
    monkeypatch.setattr(llm, "get_llm", fake_llm(w["replies"], w["llm_calls"], []))
    w["requests"] = mock_http(exa)
    w["headers"] = {"Authorization": f"Bearer {make_token(uid)}"}
    return w


async def post(client: AsyncClient, world: dict) -> httpx.Response:
    return await client.post(
        f"/projects/{PROJECT_ID}/discovery/preview", headers=world["headers"]
    )


async def test_preview_shows_our_criteria_and_exa_samples(
    client: AsyncClient, world: dict
) -> None:
    response = await post(client, world)
    assert response.status_code == 200, response.text
    data = response.json()
    plan = exa_plan()
    assert data["query"] == plan.query
    assert data["criteria"] == [c.model_dump() for c in plan.criteria]
    assert data["plan_fallback"] is False
    assert data["rules_dropped"] == 0
    assert data["exa_criteria"][0] == "Company is headquartered in the United Kingdom"
    acme, odd = data["samples"]
    assert acme["name"] == "Acme Pay"
    assert acme["domain"] == "acmepay.co.uk"
    assert acme["location"] == "London, England"
    assert len(acme["description"]) == 200
    assert odd["domain"] is None and odd["description"] is None
    # No page text or LinkedIn logo leaves the route.
    assert "Full page text" not in response.text
    assert "licdn" not in response.text

    [request] = world["requests"]
    sent = json.loads(request.content)["search"]
    assert sent == {"query": plan.query, "entity": {"type": "company"}, "count": 10}
    # Preview takes no criteria: ours are only shown, never sent.
    assert "criteria" not in sent


async def test_repeated_samples_are_shown_once(
    client: AsyncClient, world: dict
) -> None:
    # The live check: Exa listed each company twice.
    world["twice"] = True
    data = (await post(client, world)).json()
    assert [s["name"] for s in data["samples"]] == ["Acme Pay", "Odd Ltd"]


async def test_preview_is_recorded_as_spend(client: AsyncClient, world: dict) -> None:
    await post(client, world)
    [call] = world["calls"]
    assert call["org_id"] == world["profile"]["org_id"]
    assert call["kind"] == "preview"
    assert call["project_id"] == PROJECT_ID
    assert call["estimate_dollars"] == 0.01
    # No cost reported: the estimate stands.
    assert world["finished"] == [{"status": "completed", "cost_dollars": None}]


async def test_reported_cost_replaces_the_estimate(
    client: AsyncClient, world: dict
) -> None:
    world["cost"] = 0.005
    data = (await post(client, world)).json()
    assert (data["cost_dollars"], data["cost_source"]) == (0.005, "exa")
    assert world["finished"][0]["cost_dollars"] == 0.005


async def test_monthly_budget_blocks_the_preview(
    client: AsyncClient, world: dict
) -> None:
    world["monthly_cap"], world["month_spend"] = 5.0, 5.0
    response = await post(client, world)
    assert response.status_code == 409
    assert "monthly budget reached ($5.00 of $5.00)" in response.json()["detail"]
    assert world["requests"] == [] and world["llm_calls"] == []


async def test_exa_422_is_a_clear_message(client: AsyncClient, world: dict) -> None:
    world["exa_status"] = 422
    response = await post(client, world)
    assert response.status_code == 422
    assert "more specific" in response.json()["detail"]
    assert world["calls"] == []


async def test_needs_edit_access(client: AsyncClient, world: dict) -> None:
    world["can_edit"] = False
    response = await post(client, world)
    assert response.status_code == 403
    assert world["requests"] == []


async def test_preview_saves_its_plan_for_the_run(
    client: AsyncClient, world: dict
) -> None:
    response = await post(client, world)
    assert response.status_code == 200, response.text
    assert response.json()["preview_id"] == str(world["preview_id"])
    [saved] = world["saved"]
    assert saved["org_id"] == world["profile"]["org_id"]
    assert saved["project_id"] == PROJECT_ID
    assert saved["created_by"] == world["uid"]
    assert saved["plan"] == exa_plan().model_dump()
    # The snapshot is the company criteria only: role fields never reach Exa.
    assert "target_roles" not in saved["criteria"]
    assert saved["criteria"]["locations"] == PROJECT["locations"]


async def test_failed_preview_saves_nothing(client: AsyncClient, world: dict) -> None:
    world["exa_status"] = 422
    response = await post(client, world)
    assert response.status_code == 422
    assert world["saved"] == []
    assert world["cleared"] == []


async def test_preview_clears_the_projects_expired_previews(
    client: AsyncClient, world: dict
) -> None:
    response = await post(client, world)
    assert response.status_code == 200, response.text
    [cleared] = world["cleared"]
    assert cleared["org_id"] == world["profile"]["org_id"]
    assert cleared["project_id"] == PROJECT_ID
    age = datetime.now(UTC) - cleared["before"]
    assert timedelta(hours=23, minutes=59) < age <= timedelta(hours=24, minutes=1)
