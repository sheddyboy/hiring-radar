"""What "Run schedule check now" would queue and cost (25 Nov review, finding 8)."""

from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app import auth, cron
from app.config import get_settings
from app.features.activity import check_preview, queries
from app.features.runs import queries as run_queries
from app.features.schedules import queries as schedule_queries
from app.features.spend import queries as spend
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")


def project(name: str, target: int = 100, monitored: int = 0) -> dict:
    return {
        "id": uuid4(),
        "name": name,
        "target_volume": target,
        "monitored_count": monitored,
    }


def test_discovery_estimates_follow_the_caps_and_the_month_left() -> None:
    settings = get_settings()
    a, b, c = project("A"), project("B", target=5), project("C")
    due = [(a, "discovery"), (b, "discovery"), (c, "discovery")]
    out = check_preview.preview(due, {}, set(), {}, 13.0, 15.0, settings)
    per = settings.exa_cost_per_item_estimate
    costs = [i["exa_estimate"] for i in out["items"]]
    # A scheduled run asks for at most 20 (A), or the target (B); C gets what
    # is left of the month after them, nothing once it is gone.
    assert costs[0] == round(min(20 * per, 2.0 // per * per), 2)
    assert sum(costs) <= 2.0 + 1e-9
    assert out["runs_to_queue"] == 3
    assert out["month_spent"] == 13.0 and out["monthly_cap"] == 15.0
    capped = check_preview.preview(due, {}, set(), {}, 15.0, 15.0, settings)
    assert capped["exa_estimate"] == 0


def test_refresh_and_news_cost_a_search_per_monitored_company(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "search_roles_enabled", True)
    p = project("Fintech", monitored=9)
    out = check_preview.preview(
        [(p, "refresh"), (p, "signals")], {}, set(), {}, 0, 15, settings
    )
    per = settings.exa_cost_per_search_estimate
    assert [i["exa_estimate"] for i in out["items"]] == [round(9 * per, 2)] * 2
    assert [i["companies"] for i in out["items"]] == [9, 9]
    monkeypatch.setattr(settings, "search_roles_enabled", False)
    out = check_preview.preview([(p, "refresh")], {}, set(), {}, 0, 15, settings)
    assert out["exa_estimate"] == 0


def test_active_runs_are_listed_but_not_counted() -> None:
    p = project("Fintech", monitored=4)
    host = (uuid4(), p["id"])
    out = check_preview.preview(
        [(p, "discovery")],
        {host: ["c1", "c2"]},
        {(p["id"], "discovery"), (p["id"], "refresh")},
        {p["id"]: "Fintech"},
        0,
        15,
        get_settings(),
    )
    assert [i["already_active"] for i in out["items"]] == [True, True]
    assert out["items"][1] | {"project_id": None} == {
        "project_id": None,
        "project_name": "Fintech",
        "kind": "company_refresh",
        "companies": 2,
        "already_active": True,
        "exa_estimate": 0.0,
    }
    assert out["runs_to_queue"] == 0 and out["exa_estimate"] == 0


async def test_the_preview_queues_nothing(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:

    org_id, uid = uuid4(), uuid4()
    profile = {
        "id": uid,
        "org_id": org_id,
        "full_name": "T",
        "role": "consultant",
        "org_name": "O",
    }

    @asynccontextmanager
    async def open_conn():
        yield None

    async def get_profile(conn, user_id):
        return profile if user_id == uid else None

    p = project("Old test project", target=30)
    seen: list = []

    async def due_project_runs(conn, org, now):
        seen.append(org)
        return [(p, "discovery")]

    async def due_company_hosts(conn, org, now):
        return {}

    async def list_project_schedules(conn, org):
        return [p]

    async def list_active_runs(conn, org):
        return []

    async def month_spend(conn, org, now):
        return 6.52

    async def monthly_cap(conn, org):
        return 15.0

    async def create_run(*args, **kwargs):
        raise AssertionError("the preview must not queue a run")

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(auth, "open_conn", open_conn)
    monkeypatch.setattr(cron, "due_project_runs", due_project_runs)
    monkeypatch.setattr(cron, "due_company_hosts", due_company_hosts)
    monkeypatch.setattr(
        schedule_queries, "list_project_schedules", list_project_schedules
    )
    monkeypatch.setattr(queries, "list_active_runs", list_active_runs)
    monkeypatch.setattr(spend, "month_spend", month_spend)
    monkeypatch.setattr(spend, "monthly_cap", monthly_cap)
    monkeypatch.setattr(run_queries, "create_run", create_run)
    response = await client.get(
        "/activity/schedule-check",
        headers={"Authorization": f"Bearer {make_token(uid)}"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert seen == [org_id]
    assert body["runs_to_queue"] == 1
    assert body["items"][0]["project_name"] == "Old test project"
    assert body["exa_estimate"] == round(
        20 * get_settings().exa_cost_per_item_estimate, 2
    )
    assert body["month_spent"] == 6.52 and body["monthly_cap"] == 15.0
