from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.config import get_settings
from app.features.companies import queries as company_queries
from app.features.vacancies import queries, refresh, search_roles

ORG = uuid4()
NOW = datetime(2026, 11, 9, 12, tzinfo=UTC)
URL = "https://jobs.accel.com/companies/monzo/jobs/1-head-of-tax"


def found_job(**values: Any) -> dict[str, Any]:
    row = {
        "source": "search",
        "source_job_id": "jobs.accel.com/companies/monzo/jobs/1-head-of-tax?",
        "url": URL,
        "title": "Head of Tax",
        "location": "London",
        "workplace_model": None,
        "employment_type": None,
        "posted_at": None,
        "closes_at": None,
        "description_extract": "Head of Tax @ Monzo",
        "status": "unverified",
        "is_agency_ad": False,
    }
    return row | values


class World:
    def __init__(self) -> None:
        self.found: dict[str, Any] = {
            "jobs": [found_job()],
            "counts": {"searches": 1, "llm_calls": 1},
            "complete": True,
        }
        self.existing: list[dict] = []
        self.upserted: list[dict] = []
        self.closed_before: list[datetime] = []
        self.to_close: list[UUID] = []
        self.events: list[dict] = []
        self.searched: list[UUID] = []
        self.anchors: list[list[str]] = []


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()
    monkeypatch.setattr(get_settings(), "search_roles_enabled", True)

    async def find(company, anchors, now, budget=None, target_roles=None):
        w.anchors.append(anchors)
        return w.found

    async def list_aliases(conn, org_id, company_id):
        return [{"alias_domain": "monzo.co.uk"}]

    async def list_company_vacancies(conn, org_id, company_id):
        return w.existing

    async def upsert_search_roles(conn, org_id, company_id, jobs):
        w.upserted += jobs
        return {("search", j["source_job_id"]): uuid4() for j in jobs}

    async def close_unseen_search_roles(conn, org_id, company_id, before):
        w.closed_before.append(before)
        return w.to_close

    async def add_vacancy_events(conn, org_id, events):
        assert org_id == ORG
        w.events += events

    async def set_roles_searched(conn, org_id, company_id):
        w.searched.append(company_id)

    monkeypatch.setattr(search_roles, "search_roles", find)
    monkeypatch.setattr(company_queries, "list_aliases", list_aliases)
    monkeypatch.setattr(company_queries, "set_roles_searched", set_roles_searched)
    for fn in (
        list_company_vacancies,
        upsert_search_roles,
        close_unseen_search_roles,
        add_vacancy_events,
    ):
        monkeypatch.setattr(queries, fn.__name__, fn)
    return w


def company(**values: Any) -> dict[str, Any]:
    return {"id": uuid4(), "name": "Monzo", "domain": "monzo.com"} | values


async def test_new_search_roles_are_stored_with_seniority(world: World) -> None:
    counts = await search_roles.search_company_roles(None, ORG, company(), NOW)
    assert counts["search_roles"] == 1 and counts["search_roles_new"] == 1
    assert counts["searched"] == 1 and counts["llm_calls"] == 1
    [stored] = world.upserted
    assert stored["seniority"] == "director"
    [event] = world.events
    assert event["kind"] == "first_seen" and event["data"]["by"] == "search"
    assert world.anchors == [["monzo.com", "monzo.co.uk"]]
    # Roles unseen for 14 days close.
    assert world.closed_before == [NOW - timedelta(days=14)]
    assert len(world.searched) == 1


async def test_seen_again_unchanged_earns_no_event(world: World) -> None:
    world.existing = [
        {**found_job(), "id": uuid4(), "status": "unverified"},
        {"source": "greenhouse", "source_job_id": "x", "status": "verified_live"},
    ]
    counts = await search_roles.search_company_roles(None, ORG, company(), NOW)
    assert counts["search_roles_new"] == 0
    assert world.events == []


async def test_a_closed_search_role_reopens_and_unseen_ones_close(world: World) -> None:
    world.existing = [{**found_job(), "id": uuid4(), "status": "closed"}]
    gone = uuid4()
    world.to_close = [gone]
    counts = await search_roles.search_company_roles(None, ORG, company(), NOW)
    assert [e["kind"] for e in world.events] == ["reopened", "closed"]
    assert world.events[1]["vacancy_id"] == gone
    assert counts["search_roles_closed"] == 1


async def test_a_failed_search_stores_and_closes_nothing(world: World) -> None:
    world.found = {"jobs": [], "counts": {"search_failures": 1}, "complete": False}
    counts = await search_roles.search_company_roles(None, ORG, company(), NOW)
    assert counts == {"searched": 1, "search_failures": 1}
    assert world.upserted == [] and world.closed_before == [] and world.searched == []


async def test_searched_at_most_once_per_window(world: World) -> None:
    recent = company(roles_searched_at=NOW - timedelta(hours=3))
    assert await search_roles.search_company_roles(None, ORG, recent, NOW) == {}
    stale = company(roles_searched_at=NOW - timedelta(hours=30))
    assert (await search_roles.search_company_roles(None, ORG, stale, NOW))["searched"]


async def test_switched_off_does_nothing(world: World, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "search_roles_enabled", False)
    assert await search_roles.search_company_roles(None, ORG, company(), NOW) == {}
    assert world.anchors == []


def test_summary_mentions_search_roles() -> None:
    feed = {"jobs_seen": 5, "new": 1, "closed": 0}
    assert refresh.summary(feed | {"search_roles": 2, "searched": 1}) == (
        "5 roles, 1 new, 0 closed, 2 found by search"
    )
    # With no feed, the reason it was skipped still leads.
    assert refresh.summary({"no_careers_url": 1, "searched": 1}) == "no careers url"
