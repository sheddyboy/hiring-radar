from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest

from app.features.companies import queries as company_queries
from app.features.projects import queries as project_queries
from app.features.signals import handler, queries
from app.features.signals.shapes import Signal, SignalList
from app.features.spend import queries as spend
from tests.features.signals.conftest import NOW, SERIES_B, company


class FrozenDatetime(datetime):
    # The fixture articles stay within a year of "now" whatever today is.
    @classmethod
    def now(cls, tz=None):
        return NOW


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch, world) -> dict[str, Any]:
    world["replies"]["SignalList"] = SignalList(
        signals=[
            Signal(
                kind="funding",
                summary="Raised a $40m Series B.",
                source_url=SERIES_B,
                quote="raised a $40m Series B",
            )
        ]
    )
    s: dict[str, Any] = {
        "companies": [company(), company(name="Fernleaf", domain="fernleaf.co.uk")],
        "listed": [],
        "evidence": [],
        "signals": [],
        "checked": [],
        "events": [],
        "known_for": [],
    }

    async def get_project(conn, org_id, project_id):
        return {"id": project_id}

    async def list_companies_to_check(conn, org_id, project_id, ids):
        s["listed"].append(ids)
        return s["companies"]

    async def list_signals_since(conn, org_id, company_ids, since):
        s["known_for"].append(company_ids)
        return {}

    async def list_aliases(conn, org_id, company_id):
        return []

    async def add_evidence(conn, org_id, company_id, items):
        s["evidence"].extend(items)
        return len(items)

    async def evidence_ids(conn, org_id, company_id, urls):
        return {url: f"ev:{url}" for url in urls}

    async def add_signals(conn, org_id, company_id, items):
        s["signals"].extend((company_id, item) for item in items)
        return len(items)

    async def mark_checked(conn, org_id, company_id, at):
        s["checked"].append(company_id)

    async def month_spend(conn, org_id, now):
        return s.get("month_spend", 0.0)

    async def monthly_cap(conn, org_id):
        return s.get("monthly_cap", 15.0)

    async def record_call(conn, org_id, **values):
        s.setdefault("calls", []).append(values)
        return {"id": uuid4()}

    async def finish_call(conn, org_id, call_id, **values):
        s.setdefault("finished", []).append(values)

    async def get_project_company(conn, org_id, project_id, company_id):
        return {"review_flags": s.get("existing_flags", [])}

    async def add_review_flags(conn, org_id, project_id, company_id, flags):
        s.setdefault("flags", []).append((company_id, flags))

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        s["events"].append(message)

    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(queries, "list_companies_to_check", list_companies_to_check)
    monkeypatch.setattr(queries, "list_signals_since", list_signals_since)
    monkeypatch.setattr(queries, "evidence_ids", evidence_ids)
    monkeypatch.setattr(queries, "add_signals", add_signals)
    monkeypatch.setattr(queries, "mark_checked", mark_checked)
    monkeypatch.setattr(company_queries, "add_evidence", add_evidence)
    monkeypatch.setattr(company_queries, "list_aliases", list_aliases)
    monkeypatch.setattr(handler, "emit_event", emit_event)
    monkeypatch.setattr(spend, "month_spend", month_spend)
    monkeypatch.setattr(spend, "monthly_cap", monthly_cap)
    monkeypatch.setattr(spend, "record_call", record_call)
    monkeypatch.setattr(spend, "finish_call", finish_call)
    monkeypatch.setattr(company_queries, "get_project_company", get_project_company)
    monkeypatch.setattr(company_queries, "add_review_flags", add_review_flags)
    monkeypatch.setattr(handler, "datetime", FrozenDatetime)
    return s


def run_row(**payload: Any) -> dict[str, Any]:
    return {"id": uuid4(), "org_id": uuid4(), "project_id": uuid4(), "payload": payload}


async def test_run_stores_signals_with_their_evidence(store) -> None:
    stats = await handler.run(None, run_row())
    assert set(stats) == set(handler.STATS)
    assert stats["companies"] == 2 and stats["checked"] == 2
    # The fake search returns the same articles for both; only Northwind's
    # domain anchors the Series B article.
    [(company_id, item)] = store["signals"]
    assert company_id == store["companies"][0]["id"]
    assert item["evidence_id"] == f"ev:{SERIES_B}"
    assert stats["signals"] == 1
    assert len(store["checked"]) == 2
    assert store["events"][-1] == "Checked news for 2 of 2 companies"
    assert store["events"][0] == "Checking news for 2 companies"


async def test_recently_checked_companies_are_skipped(store) -> None:
    store["companies"][1]["signals_checked_at"] = NOW.replace(year=2100)
    stats = await handler.run(None, run_row())
    assert stats["skipped_recent"] == 1 and stats["companies"] == 1
    assert store["known_for"] == [[store["companies"][0]["id"]]]


async def test_an_old_check_is_due_again(store) -> None:
    store["companies"][1]["signals_checked_at"] = NOW - timedelta(days=30)
    stats = await handler.run(None, run_row())
    assert stats["skipped_recent"] == 0 and stats["companies"] == 2


async def test_named_companies_ignore_the_recheck_window(store) -> None:
    store["companies"][1]["signals_checked_at"] = NOW.replace(year=2100)
    ids = [str(c["id"]) for c in store["companies"]]
    stats = await handler.run(None, run_row(company_ids=ids))
    assert stats["companies"] == 2 and stats["skipped_recent"] == 0
    assert [str(i) for i in store["listed"][0]] == ids


async def test_a_failed_search_leaves_companies_unchecked(store, world) -> None:
    world["search_error"] = httpx.ConnectError("down")
    stats = await handler.run(None, run_row())
    assert stats["checked"] == 0 and stats["search_failures"] == 2
    assert store["checked"] == []


async def test_missing_project_fails(store, monkeypatch) -> None:
    async def get_project(conn, org_id, project_id):
        return None

    monkeypatch.setattr(project_queries, "get_project", get_project)
    with pytest.raises(ValueError, match="Project not found"):
        await handler.run(None, run_row())


async def test_funding_news_newer_than_the_stored_round_is_flagged(
    store, world
) -> None:
    from datetime import date

    world["replies"]["ArticleMatches"] = None
    world["replies"]["SignalList"] = SignalList(
        signals=[
            Signal(
                kind="funding",
                summary="Raised a $40m Series B.",
                source_url=SERIES_B,
                quote="has raised a $40m Series B",
            )
        ]
    )
    for c in store["companies"]:
        c.update(funding_date=date(2024, 1, 1), funding_stage="Series A")
    stats = await handler.run(None, run_row())

    # Only Northwind's domain anchors the article, so one company is flagged.
    assert stats["funding_flags"] == 1
    ((company_id, flags),) = store["flags"]
    assert company_id == store["companies"][0]["id"]
    (flag,) = flags
    assert flag["code"] == "funding_newer_in_news"
    assert flag["values"]["stored_date"] == "2024-01-01"
    assert flag["source_urls"] == [SERIES_B]


async def test_funding_flag_is_not_repeated_or_raised_for_older_news(
    store, world
) -> None:
    from datetime import date

    world["replies"]["SignalList"] = SignalList(
        signals=[
            Signal(
                kind="funding",
                summary="Raised a $40m Series B.",
                source_url=SERIES_B,
                quote="has raised a $40m Series B",
            )
        ]
    )
    store["existing_flags"] = [
        {"code": "funding_newer_in_news", "source_urls": [SERIES_B]}
    ]
    await handler.run(None, run_row())
    assert "flags" not in store

    store["existing_flags"] = []
    for c in store["companies"]:
        c.update(funding_date=date(2026, 11, 1), funding_stage="Series B")
    await handler.run(None, run_row())
    assert "flags" not in store


async def test_searches_are_recorded_and_stop_at_the_cap(store, world) -> None:
    world["replies"]["SignalList"] = SignalList(signals=[])
    stats = await handler.run(None, run_row())
    assert stats["exa_searches"] == 2
    assert stats["exa_cost_dollars"] == 0.014
    assert stats["exa_cost_source"] == "exa"
    (call,) = store["calls"]
    assert call["kind"] == "search" and call["units"]["searches"] == 2

    store["month_spend"] = 15.0
    stats = await handler.run(None, run_row())
    assert stats["exa_searches"] == 0 and stats["budget_skipped"] == 2
    assert stats["checked"] == 0
    assert any("Exa budget reached" in m for m in store["events"])
