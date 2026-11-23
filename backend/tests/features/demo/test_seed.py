import json
import re
from collections import Counter
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from app.db import metadata
from app.features.demo import seed
from app.features.demo.build import TABLES, build_rows, load_data
from app.features.schedules.rules import schedule_for
from app.features.signals.tables import KINDS as SIGNAL_KINDS
from app.features.spend.tables import KINDS as EXA_KINDS

NOW = datetime(2026, 11, 22, 9, 0, tzinfo=UTC)
ATS_SOURCES = {"greenhouse", "lever", "ashby", "teamtailor", "workable"}


@pytest.fixture(scope="module")
def rows() -> dict[str, list[dict[str, Any]]]:
    return build_rows(load_data(), uuid4(), uuid4(), NOW)


def all_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in all_strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in all_strings(v)]
    return []


def test_every_table_gets_rows(rows) -> None:
    assert [t for t in TABLES if not rows[t]] == []
    assert len(rows["companies"]) >= 20
    assert len(rows["vacancies"]) >= 30


def test_every_row_belongs_to_the_org(rows) -> None:
    org_ids = {r["org_id"] for t in TABLES for r in rows[t]}
    assert len(org_ids) == 1


def test_every_url_is_on_a_reserved_example_domain(rows) -> None:
    urls = [
        s
        for t in TABLES
        for r in rows[t]
        for s in all_strings(r)
        if s.startswith(("http://", "https://"))
    ]
    assert urls
    assert [u for u in urls if not urlsplit(u).hostname.endswith(".example")] == []
    domains = [c["domain"] for c in rows["companies"]]
    assert all(d.endswith(".example") for d in domains)


def test_no_contact_details_or_names_fields() -> None:
    text = json.dumps(load_data())
    assert re.search(r"[\w.+-]+@[\w-]+\.\w+", text) is None
    for note in [load_data()["research"]["notes"]]:
        assert all("name" not in c for c in note["leadership_changes"])


def test_values_fit_the_check_constraints(rows) -> None:
    pc = {r["status"] for r in rows["project_companies"]}
    assert pc <= {"new", "researching", "monitoring", "priority", "archived"}
    statuses = {v["status"] for v in rows["vacancies"]}
    assert statuses <= {"verified_live", "possibly_live", "closed", "unverified"}
    assert {s["kind"] for s in rows["company_signals"]} <= set(SIGNAL_KINDS)
    assert {e["kind"] for e in rows["exa_calls"]} <= set(EXA_KINDS)
    assert {e["category"] for e in rows["exclusions"]} == {
        "client",
        "live_assignment",
        "do_not_contact",
        "restricted",
    }
    for pv in rows["project_vacancies"]:
        assert 0 <= pv["relevance_score"] <= 100
        assert [d["dimension"] for d in pv["score_dimensions"]] == [
            "sector",
            "location",
            "seniority",
            "commercial",
            "agency_demand",
        ]


def test_verified_live_roles_only_come_from_ats_feeds(rows) -> None:
    live = {v["source"] for v in rows["vacancies"] if v["status"] == "verified_live"}
    assert live <= ATS_SOURCES


def test_unique_keys_hold(rows) -> None:
    evidence = Counter((e["company_id"], e["source_url"]) for e in rows["evidence"])
    assert max(evidence.values()) == 1
    jobs = Counter(
        (v["company_id"], v["source"], v["source_job_id"]) for v in rows["vacancies"]
    )
    assert max(jobs.values()) == 1
    links = Counter(
        (p["project_id"], p["company_id"]) for p in rows["project_companies"]
    )
    assert max(links.values()) == 1


def test_references_point_at_seeded_rows(rows) -> None:
    vacancy_ids = {v["id"] for v in rows["vacancies"]}
    company_ids = {c["id"] for c in rows["companies"]}
    project_ids = {p["id"] for p in rows["projects"]}
    run_ids = {r["id"] for r in rows["runs"]}
    assert {p["vacancy_id"] for p in rows["project_vacancies"]} <= vacancy_ids
    assert {p["company_id"] for p in rows["project_companies"]} <= company_ids
    assert {p["project_id"] for p in rows["project_companies"]} <= project_ids
    assert {e["run_id"] for e in rows["run_events"]} <= run_ids
    evidence_ids = {e["id"] for e in rows["evidence"]}
    assert {s["evidence_id"] for s in rows["company_signals"]} <= evidence_ids


def test_dates_are_relative_to_now(rows) -> None:
    assert all(v["first_seen_at"] <= NOW for v in rows["vacancies"])
    newest = max(v["first_seen_at"] for v in rows["vacancies"])
    assert (NOW - newest).days <= 3


def test_every_seeded_table_is_in_metadata() -> None:
    seed.register_all_tables()
    assert set(TABLES) <= set(metadata.tables)


class FakeResult:
    def __init__(self, value: Any) -> None:
        self.value = value

    def scalar_one_or_none(self) -> Any:
        return self.value


class FakeConn:
    def __init__(self, *values: Any) -> None:
        self.values = list(values)
        self.statements: list[Any] = []

    async def execute(self, stmt: Any, *args: Any) -> FakeResult:
        self.statements.append(stmt)
        return FakeResult(self.values.pop(0) if self.values else None)


async def test_load_refuses_an_org_that_is_not_a_demo() -> None:
    conn = FakeConn(False)
    with pytest.raises(SystemExit, match="Not a demo org"):
        await seed.load_demo(conn, uuid4())
    assert len(conn.statements) == 1  # nothing deleted or inserted


async def test_load_needs_an_admin_to_own_the_projects() -> None:
    conn = FakeConn(True, None)
    with pytest.raises(SystemExit, match="No admin"):
        await seed.load_demo(conn, uuid4())
    assert len(conn.statements) == 2


async def test_load_wipes_the_org_then_inserts_every_table() -> None:
    conn = FakeConn(True, uuid4())
    counts = await seed.load_demo(conn, uuid4(), NOW)
    writes = conn.statements[2:]
    kinds = [type(s).__name__ for s in writes]
    assert "Delete" in kinds and "Insert" in kinds
    assert kinds.index("Insert") > max(i for i, k in enumerate(kinds) if k == "Delete")
    deleted = {
        s.table.name for s in conn.statements[2:] if type(s).__name__ == "Delete"
    }
    assert "organisations" not in deleted and "profiles" not in deleted
    assert set(TABLES) <= deleted
    assert all(counts[t] > 0 for t in TABLES)


def test_the_scheduler_never_runs_the_demo_by_itself(rows) -> None:
    # Visitors start refresh, news and discovery themselves, so each sees the
    # replayed new roles and signals appear instead of finding them used up.
    org = rows["org_settings"][0]
    for project in rows["projects"]:
        row = {
            "search_frequency": project.get("search_frequency", "default"),
            "refresh_frequency": project.get("refresh_frequency", "default"),
            "org_discovery_frequency": org["discovery_frequency"],
            "org_refresh_frequency": org["refresh_frequency"],
            "run_time": "default",
            "org_run_time": org["run_time"],
            "org_weekly_day": org["weekly_day"],
            "monitors_companies": True,
        }
        for kind in ("discovery", "refresh", "signals"):
            schedule = schedule_for(row | {f"last_{kind}_at": None}, kind, NOW)
            assert schedule["state"] == "manual", (project["name"], kind)
