import json
import re
from collections import Counter
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from app.db import metadata
from app.features.candidates.checks import has_contact_details
from app.features.candidates.schemas import CandidateCreate
from app.features.demo import seed
from app.features.demo.build import TABLES, build_rows, dimensions, load_data
from app.features.demo.drafts import compose
from app.features.opportunities.checks import checked_guess
from app.features.outreach.checks import all_flags
from app.features.outreach.facts import build_facts
from app.features.schedules.rules import schedule_for
from app.features.signals.tables import KINDS as SIGNAL_KINDS
from app.features.spend.tables import KINDS as EXA_KINDS
from app.features.tasks.schedule import follow_up_dates, uk_date
from app.integrations.contacts import fake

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


EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.\w+")


def test_contact_details_only_on_fictional_people() -> None:
    # People (slice 29) are the only place a name or email may appear, and
    # each email is on its own company's reserved .example domain.
    data = load_data()
    every = data["companies"] + data["discoverable"]
    people = [(c, p) for c in every for p in c.get("people", [])]
    assert people
    for company, person in people:
        assert set(person) == {"name", "title", "email"}
        assert person["email"].endswith(f"@{company['domain']}")
        assert company["domain"].endswith(".example")
    without_people = {
        **data,
        "companies": [
            {k: v for k, v in c.items() if k != "people"} for c in data["companies"]
        ],
        "discoverable": [
            {k: v for k, v in c.items() if k != "people"} for c in data["discoverable"]
        ],
    }
    assert EMAIL.search(json.dumps(without_people)) is None
    for note in [data["research"]["notes"]]:
        assert all("name" not in c for c in note["leadership_changes"])


async def test_every_seeded_hiring_manager_has_a_fictional_person() -> None:
    # So Find contact on a seeded opportunity always finds someone.
    data = load_data()
    domains = {c["key"]: c["domain"] for c in data["companies"]}
    for spec in data["opportunities"]:
        role = spec["hiring_manager"]["role"]
        found = await fake.find_people(domains[spec["company"]], [role])
        assert found, spec
    # Scene 2 of the video: the CEO at Brightvault.
    assert await fake.find_people(domains["brightvault"], ["CEO"])


def test_only_the_sent_emails_contact_is_seeded(rows) -> None:
    # Contacts are found live (Find contact), except the one person the seeded
    # sent email went to (slice 33): Northwind Pay's fictional CEO.
    [contact] = rows["contacts"]
    assert contact["email"] == "tamsin@northwindpay.example"
    assert contact["job_title"] == "Co-founder and CEO"
    assert contact["provider_ref"] == "fake:northwind:0"
    [linked] = [o for o in rows["opportunities"] if o["contact_id"]]
    assert linked["contact_id"] == contact["id"]
    assert contact["created_at"] < rows["outreach_messages"][0]["sent_at"]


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
            "role_fit",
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


def test_opportunities_point_at_their_project_roles_and_signals(rows) -> None:
    opportunities = rows["opportunities"]
    assert len(opportunities) >= 4
    scored = {(p["project_id"], p["vacancy_id"]) for p in rows["project_vacancies"]}
    signals = {s["id"]: s for s in rows["company_signals"]}
    linked = {(p["project_id"], p["company_id"]) for p in rows["project_companies"]}
    for o in opportunities:
        assert (o["vacancy_id"] is None) != (o["signal_id"] is None)
        assert (o["project_id"], o["company_id"]) in linked
        if o["vacancy_id"]:
            assert (o["project_id"], o["vacancy_id"]) in scored
        else:
            assert signals[o["signal_id"]]["company_id"] == o["company_id"]
        assert o["stage"] in {"open", "contacted", "won", "lost"}
        assert o["hiring_manager_confidence"] in {"high", "medium", "low"}
        assert o["hiring_manager_source"] == "llm"
    ids = {o["id"] for o in opportunities}
    events = rows["opportunity_events"]
    assert {e["opportunity_id"] for e in events} == ids
    assert {e["kind"] for e in events} == {
        "created",
        "hiring_manager_set",
        "candidate_picked",
        "contact_found",
        "draft_created",
        "draft_submitted",
        "draft_approved",
        "email_sent",
        "follow_ups_scheduled",
        "stage_changed",
    }


def test_seeded_hiring_managers_are_roles_only() -> None:
    for spec in load_data()["opportunities"]:
        hm = spec["hiring_manager"]
        values = checked_guess(hm["role"], hm["reason"], hm["alternatives"])
        assert values is not None, spec
        assert values["hiring_manager_alternatives"] == hm["alternatives"]


def test_audit_rows_are_plain_json(rows) -> None:
    # The seed inserts before/after as given, with no jsonable_encoder.
    for row in rows["audit_log"]:
        json.dumps([row["before"], row["after"]])


def test_candidates_are_anonymised_and_valid() -> None:
    # Each profile passes the same rules the API applies, and no text in it
    # looks like an email, link or phone number.
    data = load_data()
    assert len(data["candidates"]) >= 6
    for spec in data["candidates"]:
        fields = {k: v for k, v in spec.items() if k != "key"}
        CandidateCreate(**fields)
        assert not any(has_contact_details(s) for s in all_strings(fields)), spec["key"]
        assert not {"name", "email", "phone", "employer"} & set(spec)


def test_seeded_and_replayed_picks_name_real_keys(rows) -> None:
    data = load_data()
    keys = {c["key"] for c in data["candidates"]}
    titles = {(c["key"], v["title"]) for c in data["companies"] for v in c["vacancies"]}
    for item in data["replay"]["candidate_match"]:
        assert item["candidate"] in keys and (item["company"], item["title"]) in titles
    [pick] = rows["opportunity_candidates"]
    candidate_ids = {c["id"] for c in rows["candidates"]}
    opportunity_ids = {o["id"] for o in rows["opportunities"]}
    assert (
        pick["candidate_id"] in candidate_ids
        and pick["opportunity_id"] in opportunity_ids
    )
    assert 0 <= pick["score"] <= 100 and pick["source"] == "llm"


def test_the_seeded_draft_states_only_what_we_hold(rows) -> None:
    [draft] = rows["outreach_messages"]
    # Seeded as sent to the fictional CEO (slice 33), so its first follow-up
    # is due when the demo starts.
    assert draft["status"] == "sent" and draft["kind"] == "first_touch"
    assert draft["submitted_at"] > draft["created_at"]
    assert draft["decided_by"] is not None and draft["sent_at"] > draft["submitted_at"]
    assert draft["contact_id"] == rows["contacts"][0]["id"]
    assert draft["smtp_message_id"].endswith("@hiringradar.example>")
    assert draft["flags"] == []
    assert draft["body"].startswith("Hello Tamsin,")
    assert draft["body"].endswith("Demo Consultant, Demo Search Partners")
    assert not has_contact_details(draft["body"])
    kinds = {f["kind"] for f in draft["facts"]}
    assert {"role", "company", "signal", "candidate", "sender"} <= kinds


@pytest.mark.parametrize("with_contact", [False, True])
def test_recorded_drafts_pass_the_checks(with_contact: bool) -> None:
    # Each recorded draft, completed from the facts its opportunity would
    # give, cites real facts and states nothing outside them.
    data = load_data()
    companies = {c["key"]: c for c in data["companies"]}
    candidates = {c["key"]: c for c in data["candidates"]}
    picks = {
        "brightvault": "coo_consumer",
        "gridspring": "cro_energy",
        "northwind": "cfo_payments",
    }
    for item in data["replay"]["outreach_draft"]:
        c = companies[item["company"]]
        [vacancy] = [v for v in c["vacancies"] if v["title"] == item["title"]]
        signals = [
            {"summary": s["summary"], "published_at": NOW}
            for s in sorted(c["signals"], key=lambda s: s["days"])
            if s["days"] <= 90
        ][:3]
        o = {
            "company_name": c["name"],
            "company_sector": c["sector"],
            "company_size_band": c["size_band"],
            "company_funding_stage": c["funding_stage"],
            "vacancy_title": vacancy["title"],
            "vacancy_location": vacancy["location"],
            "hiring_manager_role": "CEO",
        }
        person = c["people"][0] if with_contact else None
        contact = (
            {"full_name": person["name"], "job_title": person["title"]}
            if person
            else None
        )
        facts = build_facts(
            o, signals, candidates[picks[item["company"]]], contact, data["sender"]
        )
        draft = compose(facts, item)
        assert all(claim["facts"] for claim in draft["claims"]), item["company"]
        assert (
            all_flags(draft["subject"], draft["body"], facts, draft["claims"]) == []
        ), item["company"]
        first = person["name"].split()[0] if person else None
        assert draft["body"].startswith(f"Hello {first}," if first else "Hello,")


def test_the_sent_email_schedules_its_follow_ups(rows) -> None:
    [msg] = rows["outreach_messages"]
    tasks = sorted(rows["tasks"], key=lambda t: t["step"])
    assert [(t["step"], t["kind"], t["status"]) for t in tasks] == [
        (1, "email", "open"),
        (2, "email", "open"),
    ]
    assert all(t["opportunity_id"] == msg["opportunity_id"] for t in tasks)
    # NOW is a Sunday: step 1 fell due on the Friday before, step 2 is later.
    today = uk_date(NOW)
    assert tasks[0]["due_on"] == date(2026, 11, 20) < today < tasks[1]["due_on"]
    assert [d for _, d in follow_up_dates(msg["sent_at"])] == [
        t["due_on"] for t in tasks
    ]
    kinds = [
        e["kind"]
        for e in rows["opportunity_events"]
        if e["opportunity_id"] == msg["opportunity_id"]
    ]
    assert kinds[-6:] == [
        "draft_created",
        "draft_submitted",
        "draft_approved",
        "email_sent",
        "stage_changed",
        "follow_ups_scheduled",
    ]
    [sent] = [o for o in rows["opportunities"] if o["id"] == msg["opportunity_id"]]
    assert sent["stage"] == "contacted"


def test_on_a_weekday_follow_up_one_is_due_today() -> None:
    wednesday = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
    rows = build_rows(load_data(), uuid4(), uuid4(), wednesday)
    step_one = next(t for t in rows["tasks"] if t["step"] == 1)
    assert step_one["due_on"] == date(2026, 11, 25)


def test_a_seeded_part_override_names_what_holds_the_overall_down() -> None:
    s = {"score": 72, "why": "x", "parts": {"location": [30, "Outside the UK"]}}
    vacancy = {"title": "VP Finance", "location": "Amsterdam"}
    parts = {d["dimension"]: d for d in dimensions(s, vacancy, {"sector": "Payments"})}
    assert parts["location"] == {
        "dimension": "location",
        "score": 30,
        "reason": "Outside the UK",
    }
    # The other parts keep their offsets from the overall.
    assert parts["sector"]["score"] == 78 and parts["role_fit"]["score"] == 74
    assert list(parts) == [
        "sector",
        "role_fit",
        "location",
        "seniority",
        "commercial",
        "agency_demand",
    ]
