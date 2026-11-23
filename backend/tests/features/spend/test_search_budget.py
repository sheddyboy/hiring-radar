from uuid import uuid4

import pytest

from app.config import get_settings
from app.features.spend import queries as spend
from app.features.spend import search_budget


@pytest.fixture
def recorded(monkeypatch) -> dict:
    seen: dict = {"spent": 0.0, "calls": [], "finished": []}

    async def month_spend(conn, org_id, now):
        return seen["spent"]

    async def monthly_cap(conn, org_id):
        return seen.get("cap", 15.0)

    async def record_call(conn, org_id, **values):
        seen["calls"].append(values)
        return {"id": uuid4()}

    async def finish_call(conn, org_id, call_id, **values):
        seen["finished"].append(values)

    monkeypatch.setattr(spend, "month_spend", month_spend)
    monkeypatch.setattr(spend, "monthly_cap", monthly_cap)
    monkeypatch.setattr(spend, "record_call", record_call)
    monkeypatch.setattr(spend, "finish_call", finish_call)
    return seen


async def test_charges_until_the_cap(recorded, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "exa_run_budget_dollars", 0.025)
    budget = await search_budget.open_budget(None, uuid4())

    assert search_budget.can_search(budget)
    search_budget.charge(budget, 0.007)
    assert search_budget.can_search(budget)
    search_budget.charge(budget, None)  # no cost reported: the $0.01 estimate
    assert not search_budget.can_search(budget)
    assert search_budget.budget_stats(budget) == {
        "exa_searches": 2,
        "exa_cost_dollars": 0.017,
        "exa_cost_source": "estimate",
        "budget_skipped": 1,
    }


async def test_month_left_caps_below_the_run_budget(recorded) -> None:
    recorded["spent"] = 14.995
    budget = await search_budget.open_budget(None, uuid4())
    assert budget["cap"] == pytest.approx(0.005)
    assert not search_budget.can_search(budget)


async def test_one_row_per_run(recorded) -> None:
    run = {"id": uuid4(), "org_id": uuid4(), "project_id": uuid4()}
    budget = await search_budget.open_budget(None, run["org_id"])
    await search_budget.record_searches(None, run, budget)
    assert recorded["calls"] == []

    search_budget.charge(budget, 0.007)
    search_budget.charge(budget, 0.006)
    await search_budget.record_searches(None, run, budget)
    (call,) = recorded["calls"]
    assert call["kind"] == "search"
    assert call["units"] == {"searches": 2, "skipped": 0}
    assert recorded["finished"][0]["cost_dollars"] == pytest.approx(0.013)


async def test_cap_is_what_is_left_of_the_org_cap(recorded) -> None:
    # $4.90 spent of an admin's $5 cap leaves $0.10, under the $3 run budget.
    recorded["spent"], recorded["cap"] = 4.9, 5.0
    budget = await search_budget.open_budget(None, uuid4())
    assert round(budget["cap"], 2) == 0.1
