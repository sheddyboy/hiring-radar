from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.spend import queries, routes
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

PROJECT = uuid4()


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> dict:
    s: dict = {"profiles": {}, "caps": {}, "audit": [], "rows": [], "recent": []}

    @asynccontextmanager
    async def open_conn():
        yield None

    async def get_profile(conn, uid):
        return s["profiles"].get(uid)

    async def saved_monthly_cap(conn, org_id):
        return s["caps"].get(org_id)

    async def monthly_cap(conn, org_id):
        return s["caps"].get(org_id, 15.0)

    async def save_monthly_cap(conn, org_id, user_id, dollars):
        if dollars is None:
            s["caps"].pop(org_id, None)
        else:
            s["caps"][org_id] = dollars

    async def month_breakdown(conn, org_id, now):
        s["breakdown_org"] = org_id
        return s["rows"]

    async def recent_calls(conn, org_id):
        return s["recent"]

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s["audit"].append({"entity": entity, "action": action, **kw})

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(auth, "open_conn", open_conn)
    for name, fake in {
        "saved_monthly_cap": saved_monthly_cap,
        "monthly_cap": monthly_cap,
        "save_monthly_cap": save_monthly_cap,
        "month_breakdown": month_breakdown,
        "recent_calls": recent_calls,
    }.items():
        monkeypatch.setattr(queries, name, fake)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    return s


def add_user(store: dict, role: str) -> tuple[UUID, dict]:
    uid = uuid4()
    store["profiles"][uid] = {
        "id": uid,
        "org_id": uuid4(),
        "full_name": "Test User",
        "role": role,
        "org_name": "Demo Search Partners",
    }
    return store["profiles"][uid]["org_id"], {
        "Authorization": f"Bearer {make_token(uid)}"
    }


async def test_anyone_reads_the_default_cap(client: AsyncClient, store: dict) -> None:
    _, headers = add_user(store, "consultant")
    response = await client.get("/settings/exa-budget", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "monthly_budget_dollars": 15.0,
        "is_default": True,
        "default_dollars": 15.0,
    }


async def test_admin_sets_and_resets_the_cap(client: AsyncClient, store: dict) -> None:
    _, headers = add_user(store, "admin")
    body = {"monthly_budget_dollars": 5}
    response = await client.put("/settings/exa-budget", json=body, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["monthly_budget_dollars"] == 5.0
    assert response.json()["is_default"] is False

    reset = {"monthly_budget_dollars": None}
    response = await client.put("/settings/exa-budget", json=reset, headers=headers)
    assert response.json()["is_default"] is True
    assert store["audit"] == [
        {
            "entity": "org_settings",
            "action": "update",
            "before": {"exa_monthly_budget_dollars": None},
            "after": {"exa_monthly_budget_dollars": 5.0},
        },
        {
            "entity": "org_settings",
            "action": "update",
            "before": {"exa_monthly_budget_dollars": 5.0},
            "after": {"exa_monthly_budget_dollars": None},
        },
    ]


async def test_consultant_cannot_change_the_cap(
    client: AsyncClient, store: dict
) -> None:
    _, headers = add_user(store, "consultant")
    body = {"monthly_budget_dollars": 50}
    response = await client.put("/settings/exa-budget", json=body, headers=headers)
    assert response.status_code == 403
    assert store["caps"] == {} and store["audit"] == []


@pytest.mark.parametrize("dollars", [-1, 20000, "lots"])
async def test_rejects_invalid_caps(client: AsyncClient, store: dict, dollars) -> None:
    _, headers = add_user(store, "admin")
    body = {"monthly_budget_dollars": dollars}
    response = await client.put("/settings/exa-budget", json=body, headers=headers)
    assert response.status_code == 422


async def test_summary_totals_by_kind_and_project(
    client: AsyncClient, store: dict
) -> None:
    org_id, headers = add_user(store, "consultant")
    store["caps"][org_id] = 10.0

    def row(kind, project_id, name, source, calls, dollars):
        return {
            "kind": kind,
            "project_id": project_id,
            "project_name": name,
            "cost_source": source,
            "calls": calls,
            "dollars": dollars,
        }

    store["rows"] = [
        row("webset_search", PROJECT, "Fintech", "exa", 2, 1.76),
        row("webset_search", PROJECT, "Fintech", "estimate", 1, 0.5),
        row("search", PROJECT, "Fintech", "exa", 1, 0.14),
        row("preview", None, None, "estimate", 1, 0.01),
    ]
    store["recent"] = [
        {
            "id": uuid4(),
            "kind": "webset_search",
            "status": "completed",
            "cost_dollars": 1.76,
            "cost_source": "exa",
            "project_id": PROJECT,
            "project_name": "Fintech",
            "run_id": uuid4(),
            "dashboard_url": "https://websets.exa.ai/websets/ws_1",
            "created_at": datetime(2026, 11, 22, tzinfo=UTC),
        }
    ]
    response = await client.get("/spend/summary", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert store["breakdown_org"] == org_id
    assert data["monthly_budget_dollars"] == 10.0
    assert data["spent_dollars"] == 2.41
    assert data["estimated_dollars"] == 0.51
    assert data["by_kind"] == [
        {"kind": "webset_search", "calls": 3, "dollars": 2.26},
        {"kind": "search", "calls": 1, "dollars": 0.14},
        {"kind": "preview", "calls": 1, "dollars": 0.01},
    ]
    assert data["by_project"] == [
        {
            "project_id": str(PROJECT),
            "project_name": "Fintech",
            "calls": 4,
            "dollars": 2.4,
        },
        {"project_id": None, "project_name": None, "calls": 1, "dollars": 0.01},
    ]
    assert data["recent"][0]["dashboard_url"] == "https://websets.exa.ai/websets/ws_1"


async def test_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/spend/summary")).status_code == 401
    assert (await client.get("/settings/exa-budget")).status_code == 401
