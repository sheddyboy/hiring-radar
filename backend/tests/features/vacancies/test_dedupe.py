from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest

from app.features.vacancies import dedupe, queries

ORG = uuid4()
T0 = datetime(2026, 11, 1, tzinfo=UTC)


def row(title: str, source: str = "search", **values: Any) -> dict[str, Any]:
    return {
        "id": uuid4(),
        "source": source,
        "title": title,
        "location": None,
        "status": "verified_live" if source != "search" else "unverified",
        "first_seen_at": T0,
        "duplicate_of": None,
        **values,
    }


def test_titles_match_without_noise_company_or_punctuation() -> None:
    same = dedupe.norm_title("Data Director, EU (m/f/d) @ Monzo", "Monzo")
    assert (
        same == dedupe.norm_title("Data Director - EU", "Monzo") == "data director eu"
    )
    assert dedupe.norm_title("Data Director", "Monzo") != same


def test_typos_match_but_different_roles_do_not() -> None:
    # Found live: Jobgether copied Griffin's "Commercial Lead" with a typo.
    assert dedupe.same_title("commerical lead", "commercial lead")
    assert not dedupe.same_title("head of data", "head of risk")
    assert not dedupe.same_title("product director", "product designer")
    assert not dedupe.same_title("data director", "data director eu")


def test_places_match_when_either_is_missing_or_they_share_a_place() -> None:
    assert dedupe.same_place(None, "London")
    assert dedupe.same_place("London or Remote (UK)", "Cardiff, London")
    assert not dedupe.same_place("New York", "London or Remote (UK)")
    # "Remote UK" names no particular place, so like a missing one it fits.
    assert dedupe.same_place("Remote UK", "Dublin")


def test_search_roles_point_at_the_live_feed_role() -> None:
    live = row("Senior Director of Global Tax", "greenhouse", location="London")
    copy = row("Senior Director of Global Tax", location="London or Remote (UK)")
    elsewhere = row("Senior Director of Global Tax", location="New York")
    targets = dedupe.duplicate_targets([live, copy, elsewhere], "Monzo")
    assert targets == {copy["id"]: live["id"], elsewhere["id"]: None}


def test_closed_feed_roles_free_their_duplicates() -> None:
    gone = row("Head of Tax", "greenhouse", status="closed")
    copy = row("Head of Tax", duplicate_of=gone["id"])
    assert dedupe.duplicate_targets([gone, copy], "Monzo") == {copy["id"]: None}


def test_the_same_advert_on_several_boards_keeps_the_earliest() -> None:
    first = row("Data Director, Growth and Marketing")
    later = row(
        "Data Director - Growth and Marketing", first_seen_at=T0 + timedelta(days=2)
    )
    other = row("Head of Data", first_seen_at=T0 + timedelta(days=1))
    closed = row("Data Director, Growth and Marketing", status="closed")
    targets = dedupe.duplicate_targets([later, other, first, closed], "Monzo")
    assert targets == {first["id"]: None, other["id"]: None, later["id"]: first["id"]}


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    s: dict[str, Any] = {"rows": [], "set": [], "events": []}

    async def list_company_vacancies(conn, org_id, company_id):
        return s["rows"]

    async def set_duplicate_of(conn, org_id, vacancy_id, target):
        assert org_id == ORG
        s["set"].append((vacancy_id, target))

    async def add_vacancy_events(conn, org_id, events):
        s["events"] += events

    for fn in (list_company_vacancies, set_duplicate_of, add_vacancy_events):
        monkeypatch.setattr(queries, fn.__name__, fn)
    return s


async def test_dedupe_sets_and_clears_with_readable_events(store) -> None:
    live = row("Head of Tax", "greenhouse")
    copy = row("Head of Tax")
    freed = row("Head of Risk", duplicate_of=uuid4())
    store["rows"] = [live, copy, freed]
    counts = await dedupe.dedupe_company(None, ORG, {"id": uuid4(), "name": "Monzo"})
    assert counts == {"search_duplicates": 1}
    assert set(store["set"]) == {(copy["id"], live["id"]), (freed["id"], None)}
    by_role = {e["vacancy_id"]: e for e in store["events"]}
    assert by_role[copy["id"]]["data"]["changes"]["duplicate_of"] == {
        "old": None,
        "new": "Head of Tax",
    }
    assert by_role[copy["id"]]["data"]["duplicate_of_id"] == live["id"]


async def test_unchanged_targets_write_nothing(store) -> None:
    live = row("Head of Tax", "greenhouse")
    copy = row("Head of Tax")
    copy["duplicate_of"] = live["id"]
    store["rows"] = [live, copy]
    await dedupe.dedupe_company(None, ORG, {"id": uuid4(), "name": "Monzo"})
    assert store["set"] == [] and store["events"] == []


async def test_set_duplicate_of_filters_org() -> None:
    from tests.features.vacancies.test_queries import FakeConn

    conn = FakeConn()
    await queries.set_duplicate_of(conn, ORG, uuid4(), None)
    assert "vacancies.org_id = " in conn.sql[0]
    assert "changed_at" not in conn.sql[0]
