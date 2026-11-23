import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest

from app.features.companies import queries as company_queries
from app.features.projects import queries as project_queries
from app.features.schedules import queries as schedule_queries
from app.features.schedules.rules import ORG_DEFAULTS
from app.features.spend import queries as spend
from app.features.vacancies import queries, refresh, scoring
from app.features.vacancies.sources import greenhouse
from tests.conftest import FIXTURES, load_fixture

ORG = uuid4()
PROJECT = uuid4()


class Store:
    """In-memory stand-in for the vacancy queries, keyed like the real table."""

    def __init__(self) -> None:
        self.vacancies: dict[tuple, dict] = {}
        self.events: list[dict] = []
        self.ats: list[tuple] = []
        self.origins: list[str] = []
        self.cleared: list[UUID] = []
        self.careers: list[tuple] = []
        self.progress: list[str] = []
        self.refreshed: list[UUID] = []

    async def list_company_vacancies(self, conn, org_id, company_id) -> list[dict]:
        return [
            dict(v) for v in self.vacancies.values() if v["company_id"] == company_id
        ]

    async def upsert_vacancies(self, conn, org_id, company_id, jobs) -> dict:
        ids = {}
        for job in jobs:
            key = (company_id, job["source"], job["source_job_id"])
            row = self.vacancies.get(key) or {"id": uuid4(), "company_id": company_id}
            row.update(job, status="verified_live")
            self.vacancies[key] = row
            ids[(job["source"], job["source_job_id"])] = row["id"]
        return ids

    async def close_vacancies(self, conn, org_id, vacancy_ids) -> None:
        for row in self.vacancies.values():
            if row["id"] in vacancy_ids:
                row["status"] = "closed"

    async def add_vacancy_events(self, conn, org_id, events) -> None:
        assert org_id == ORG
        self.events += events

    async def set_company_ats(
        self, conn, org_id, company_id, provider, board, origin
    ) -> None:
        self.ats.append((company_id, provider, board))
        self.origins.append(origin)

    async def clear_company_ats(self, conn, org_id, company_id) -> None:
        self.cleared.append(company_id)

    async def set_company_careers_url(self, conn, org_id, company_id, url) -> None:
        assert org_id == ORG
        self.careers.append((company_id, url))

    async def emit_event(self, conn, org_id, run_id, kind, message, data=None) -> None:
        self.progress.append(message)

    async def set_company_refreshed(self, conn, org_id, company_id) -> None:
        assert org_id == ORG
        self.refreshed.append(company_id)

    async def get_org_settings(self, conn, org_id) -> dict:
        return dict(ORG_DEFAULTS)

    def kinds(self) -> list[str]:
        return [e["kind"] for e in self.events]


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    store = Store()
    for name in (
        "list_company_vacancies",
        "upsert_vacancies",
        "close_vacancies",
        "add_vacancy_events",
    ):
        monkeypatch.setattr(queries, name, getattr(store, name))
    monkeypatch.setattr(company_queries, "set_company_ats", store.set_company_ats)
    monkeypatch.setattr(company_queries, "clear_company_ats", store.clear_company_ats)
    monkeypatch.setattr(
        company_queries, "set_company_careers_url", store.set_company_careers_url
    )
    monkeypatch.setattr(
        company_queries, "set_company_refreshed", store.set_company_refreshed
    )
    monkeypatch.setattr(schedule_queries, "get_org_settings", store.get_org_settings)
    monkeypatch.setattr(refresh, "emit_event", store.emit_event)

    async def month_spend(conn, org_id, now):
        return 0.0

    async def monthly_cap(conn, org_id):
        return 15.0

    async def record_call(conn, org_id, **values):
        return {"id": uuid4()}

    async def finish_call(conn, org_id, call_id, **values):
        return None

    monkeypatch.setattr(spend, "month_spend", month_spend)
    monkeypatch.setattr(spend, "monthly_cap", monthly_cap)
    monkeypatch.setattr(spend, "record_call", record_call)
    monkeypatch.setattr(spend, "finish_call", finish_call)
    return store


def company(**values: Any) -> dict[str, Any]:
    return {
        "id": uuid4(),
        "name": "Monzo",
        "domain": "monzo.com",
        "careers_url": None,
        "ats_provider": "greenhouse",
        "ats_board": "monzo",
        "refresh_frequency": "default",
        "last_refreshed_at": None,
        **values,
    }


async def fixture_jobs(mock_http) -> list[dict]:
    mock_http(
        lambda req: httpx.Response(200, json=load_fixture("greenhouse_jobs.json"))
    )
    return await greenhouse.fetch_jobs("monzo")


async def test_rerun_adds_no_duplicates_or_events(store: Store, mock_http) -> None:
    jobs = await fixture_jobs(mock_http)
    company_id = uuid4()

    first = await refresh.sync_company(None, ORG, company_id, jobs)
    assert first == {"jobs_seen": 2, "new": 2, "closed": 0}
    second = await refresh.sync_company(None, ORG, company_id, jobs)
    assert second == {"jobs_seen": 2, "closed": 0}
    assert len(store.vacancies) == 2
    assert store.kinds() == ["first_seen", "first_seen"]


async def test_changed_closed_and_reopened(store: Store, mock_http) -> None:
    jobs = await fixture_jobs(mock_http)
    company_id = uuid4()
    await refresh.sync_company(None, ORG, company_id, jobs)
    store.events.clear()

    # Second role leaves the feed, first is renamed.
    renamed = {**jobs[0], "title": "Senior Android Engineer"}
    counts = await refresh.sync_company(None, ORG, company_id, [renamed])
    assert counts == {"jobs_seen": 1, "changed": 1, "closed": 1}
    changed, closed = store.events
    assert changed["kind"] == "changed"
    assert changed["data"]["changes"]["title"] == {
        "old": "Android Engineer",
        "new": "Senior Android Engineer",
    }
    assert closed["kind"] == "closed"
    store.events.clear()

    # It comes back.
    counts = await refresh.sync_company(None, ORG, company_id, [renamed, jobs[1]])
    assert counts == {"jobs_seen": 2, "reopened": 1, "closed": 0}
    assert store.kinds() == ["reopened"]


async def test_empty_feed_closes_every_open_role(store: Store, mock_http) -> None:
    jobs = await fixture_jobs(mock_http)
    company_id = uuid4()
    await refresh.sync_company(None, ORG, company_id, jobs)

    counts = await refresh.sync_company(None, ORG, company_id, [])
    assert counts["closed"] == 2
    # Already closed roles are not closed again.
    counts = await refresh.sync_company(None, ORG, company_id, [])
    assert counts["closed"] == 0


@pytest.mark.parametrize("source", ["manual", "search"])
async def test_manual_and_search_roles_are_never_closed_by_a_feed(
    store: Store, mock_http, source: str
) -> None:
    jobs = await fixture_jobs(mock_http)
    company_id = uuid4()
    role = {
        "id": uuid4(),
        "company_id": company_id,
        "source": source,
        "source_job_id": "m1",
        "status": "possibly_live",
    }
    store.vacancies[(company_id, source, "m1")] = role
    counts = await refresh.sync_company(None, ORG, company_id, jobs)
    assert counts["closed"] == 0
    assert role["status"] == "possibly_live"


async def test_duplicate_job_in_feed_is_stored_once(store: Store, mock_http) -> None:
    jobs = await fixture_jobs(mock_http)
    counts = await refresh.sync_company(None, ORG, uuid4(), [jobs[0], jobs[0]])
    assert counts["jobs_seen"] == 1
    assert len(store.vacancies) == 1


async def test_failed_fetch_closes_nothing(store: Store, mock_http) -> None:
    jobs = await fixture_jobs(mock_http)
    monzo = company()
    await refresh.sync_company(None, ORG, monzo["id"], jobs)

    mock_http(lambda req: httpx.Response(500, json={}))
    counts = await refresh.refresh_company(None, ORG, monzo)
    assert counts == {"fetch_failures": 1}
    assert all(v["status"] == "verified_live" for v in store.vacancies.values())
    assert store.cleared == []


async def test_detects_and_saves_ats(store: Store, mock_http) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "acme.com":
            return httpx.Response(
                200, text='<a href="https://boards.greenhouse.io/acme">Jobs</a>'
            )
        return httpx.Response(200, json={"jobs": [], "meta": {"total": 0}})

    mock_http(handler)
    acme = company(
        ats_provider=None, ats_board=None, careers_url="https://acme.com/careers"
    )
    counts = await refresh.refresh_company(None, ORG, acme)
    assert counts == {"fetched": 1, "jobs_seen": 0, "closed": 0}
    assert store.ats == [(acme["id"], "greenhouse", "acme")]
    assert store.origins == ["detected"]


@pytest.mark.parametrize(
    ("values", "stat"),
    [
        ({"ats_provider": None, "ats_board": None}, "no_careers_url"),
        ({"ats_provider": "workday", "ats_board": "acme"}, "unsupported_source"),
    ],
)
async def test_skips_companies_it_cannot_fetch(
    store: Store, mock_http, values: dict, stat: str
) -> None:
    mock_http(lambda req: httpx.Response(404))
    assert await refresh.refresh_company(None, ORG, company(**values)) == {stat: 1}


async def test_no_ats_found(store: Store, mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, text="<p>No jobs board here</p>"))
    acme = company(ats_provider=None, ats_board=None, careers_url="https://acme.com")
    counts = await refresh.refresh_company(None, ORG, acme)
    assert counts == {"no_ats": 1, "jobs_seen": 0, "closed": 0}
    assert store.ats == []


async def test_company_span_wraps_its_ats_spans(store: Store, mock_http, spans) -> None:
    mock_http(lambda req: httpx.Response(200, text="<p>No jobs board here</p>"))
    acme = company(ats_provider=None, ats_board=None, careers_url="https://acme.com")
    await refresh.traced_refresh_company(None, ORG, acme)
    by_name = {span.name: span for span in spans.get_finished_spans()}
    outer = by_name["refresh.company"]
    assert outer.attributes["company.domain"] == acme["domain"]
    assert outer.attributes["company.careers_url"] == "https://acme.com"
    assert "company.ats" not in outer.attributes
    assert json.loads(outer.attributes["output.value"])["summary"] == "no ats"
    for name in ("ats.detect", "ats.probe", "ats.careers_page"):
        assert by_name[name].parent.span_id == outer.context.span_id


async def test_run_totals_stats(
    store: Store, mock_http, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def get_project(conn, org_id: UUID, project_id: UUID) -> dict:
        return {"id": project_id}

    async def monitored(conn, org_id: UUID, project_id: UUID, ids=None) -> list[dict]:
        acme = company(
            name="Acme", domain="acme.com", ats_provider=None, ats_board=None
        )
        return [company(), acme]

    async def score_project(conn, run: dict, project: dict) -> dict:
        return {"scored": 2, "llm_calls": 1}

    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(queries, "list_monitored_companies", monitored)
    monkeypatch.setattr(scoring, "score_project", score_project)

    def handler(request: httpx.Request) -> httpx.Response:
        # Acme's own site shows no careers page, so it stays without one.
        if request.url.host == "acme.com":
            return httpx.Response(404)
        return httpx.Response(200, json=load_fixture("greenhouse_jobs.json"))

    mock_http(handler)

    run = {"id": uuid4(), "org_id": ORG, "project_id": PROJECT}
    stats = await refresh.run(None, run)
    assert stats["companies"] == 2
    assert stats["fetched"] == 1
    assert stats["no_careers_url"] == 1
    assert stats["new"] == 2
    assert stats["fetch_failures"] == 0
    assert stats["scored"] == 2
    assert stats["llm_calls"] == 1
    # Search roles are off in tests, so no Exa searches, but the stats say so.
    assert stats["exa_searches"] == 0 and stats["budget_skipped"] == 0
    assert store.progress == [
        "Refreshing 2 monitored companies",
        "Monzo: 2 roles, 2 new, 0 closed",
        "Acme: no careers url",
    ]
    # Every company a run reaches is marked, whatever it found.
    assert len(store.refreshed) == 2


def run_world(
    monkeypatch: pytest.MonkeyPatch, companies: list[dict], projects: list[dict]
) -> dict:
    # A run's project, its monitored companies (filtered by company_ids like
    # the real query) and the projects monitoring them; records scoring.
    seen: dict = {"scored": [], "ids": None}

    async def get_project(conn, org_id: UUID, project_id: UUID) -> dict:
        return {"id": project_id}

    async def monitored(conn, org_id, project_id, ids=None) -> list[dict]:
        seen["ids"] = ids
        return [c for c in companies if ids is None or c["id"] in ids]

    async def monitoring_projects(conn, org_id, company_ids) -> list[dict]:
        seen["monitoring_for"] = company_ids
        return projects

    async def score_project(conn, run: dict, project: dict) -> dict:
        seen["scored"].append(project["id"])
        return {"scored": 1, "llm_calls": 1}

    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(queries, "list_monitored_companies", monitored)
    monkeypatch.setattr(queries, "list_monitoring_projects", monitoring_projects)
    monkeypatch.setattr(scoring, "score_project", score_project)
    return seen


async def test_company_run_refreshes_only_named_companies_and_scores_every_project(
    store: Store, mock_http, monkeypatch: pytest.MonkeyPatch
) -> None:
    sokin = company(name="Sokin", refresh_frequency="every_2_hours")
    other = company(name="Other")
    projects = [{"id": PROJECT}, {"id": uuid4()}]
    seen = run_world(monkeypatch, [sokin, other], projects)
    mock_http(
        lambda req: httpx.Response(200, json=load_fixture("greenhouse_jobs.json"))
    )

    run = {
        "id": uuid4(),
        "org_id": ORG,
        "project_id": PROJECT,
        "payload": {"company_ids": [str(sokin["id"])]},
    }
    stats = await refresh.run(None, run)
    assert seen["ids"] == [sokin["id"]]
    assert stats["companies"] == 1 and stats["fetched"] == 1
    assert store.refreshed == [sokin["id"]]
    assert seen["monitoring_for"] == [sokin["id"]]
    assert seen["scored"] == [p["id"] for p in projects]
    assert stats["scored"] == 2 and stats["llm_calls"] == 2
    assert store.progress[0] == "Refreshing on its own schedule: Sokin"


async def test_project_run_skips_companies_up_to_date_on_their_own_schedule(
    store: Store, mock_http, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    fresh = company(
        name="Fresh", refresh_frequency="every_2_hours", last_refreshed_at=now
    )
    stale = company(
        name="Stale",
        refresh_frequency="every_2_hours",
        last_refreshed_at=now - timedelta(hours=3),
    )
    follows = company(name="Follows", last_refreshed_at=now)
    seen = run_world(monkeypatch, [fresh, stale, follows], [])
    mock_http(
        lambda req: httpx.Response(200, json=load_fixture("greenhouse_jobs.json"))
    )

    run = {"id": uuid4(), "org_id": ORG, "project_id": PROJECT, "payload": {}}
    stats = await refresh.run(None, run)
    assert seen["ids"] is None
    assert stats["up_to_date"] == 1
    assert stats["fetched"] == 2
    assert store.refreshed == [stale["id"], follows["id"]]
    assert "Fresh: up to date on its own schedule" in store.progress
    # A project run scores only its own project.
    assert seen["scored"] == [PROJECT]


async def test_company_is_marked_refreshed_even_when_its_fetch_fails(
    store: Store, mock_http, monkeypatch: pytest.MonkeyPatch
) -> None:
    acme = company(name="Acme")
    run_world(monkeypatch, [acme], [])
    mock_http(lambda req: httpx.Response(503))

    run = {"id": uuid4(), "org_id": ORG, "project_id": PROJECT}
    stats = await refresh.run(None, run)
    assert stats["fetch_failures"] == 1
    assert store.refreshed == [acme["id"]]


async def test_stored_board_skips_detection(store: Store, mock_http) -> None:
    # A board set by hand is fetched straight away; the careers page is not read.
    seen = mock_http(
        lambda req: httpx.Response(200, json=load_fixture("greenhouse_jobs.json"))
    )
    curve = company(name="Curve", careers_url="https://curve.com/careers")
    counts = await refresh.refresh_company(None, ORG, curve)
    assert counts["fetched"] == 1 and counts["new"] == 2
    assert [r.url.host for r in seen] == ["boards-api.greenhouse.io"]
    assert store.ats == []


async def test_probes_saves_and_fetches_board(store: Store, mock_http) -> None:
    # SumUp's careers page shows no board, but its Greenhouse board is named.
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "sumup.com":
            return httpx.Response(200, text="<p>Join us</p>")
        if path == "/v1/boards/sumup":
            return httpx.Response(200, json=load_fixture("greenhouse_board.json"))
        if path == "/v1/boards/sumup/jobs":
            return httpx.Response(200, json=load_fixture("greenhouse_jobs.json"))
        return httpx.Response(404)

    mock_http(handler)
    sumup = company(
        name="SumUp",
        domain="sumup.com",
        ats_provider=None,
        ats_board=None,
        careers_url="https://sumup.com/careers",
    )
    counts = await refresh.refresh_company(None, ORG, sumup)
    assert counts == {"probed": 1, "fetched": 1, "jobs_seen": 2, "new": 2, "closed": 0}
    assert store.ats == [(sumup["id"], "greenhouse", "sumup")]
    assert store.origins == ["probed"]


def ashby_page(site: str) -> str:
    return (
        (FIXTURES / "ashby_board_page.html")
        .read_text()
        .replace("https://www.quantexa.com/", site)
    )


async def test_teamtailor_careers_site_is_detected_and_fetched(
    store: Store, mock_http
) -> None:
    # Sokin's careers page is a Teamtailor site on its own domain.
    careers = (FIXTURES / "careers_teamtailor.html").read_text()
    feed = (FIXTURES / "teamtailor_jobs.rss").read_text()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "careers.sokin.com":
            if request.url.path == "/jobs.rss":
                return httpx.Response(200, text=feed)
            return httpx.Response(200, text=careers)
        return httpx.Response(404)

    mock_http(handler)
    sokin = company(
        name="Sokin",
        domain="sokin.com",
        ats_provider=None,
        ats_board=None,
        careers_url="https://careers.sokin.com/",
    )
    counts = await refresh.refresh_company(None, ORG, sokin)
    assert counts == {"fetched": 1, "jobs_seen": 3, "new": 3, "closed": 0}
    assert store.ats == [(sokin["id"], "teamtailor", "careers.sokin.com")]
    assert store.origins == ["detected"]
    assert {row["source"] for row in store.vacancies.values()} == {"teamtailor"}
    assert {row["status"] for row in store.vacancies.values()} == {"verified_live"}


async def test_workable_careers_link_is_checked_and_fetched(
    store: Store, mock_http
) -> None:
    # Plum's careers URL is its Workable account, so no page is fetched.
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/widget/accounts/withplum":
            return httpx.Response(200, json=load_fixture("workable_jobs.json"))
        if request.url.path == "/api/v1/accounts/withplum":
            return httpx.Response(200, json=load_fixture("workable_account.json"))
        return httpx.Response(404)

    mock_http(handler)
    plum = company(
        name="Plum",
        domain="withplum.com",
        ats_provider=None,
        ats_board=None,
        careers_url="https://apply.workable.com/withplum/",
    )
    counts = await refresh.refresh_company(None, ORG, plum)
    assert counts == {"fetched": 1, "jobs_seen": 3, "new": 3, "closed": 0}
    assert store.ats == [(plum["id"], "workable", "withplum")]
    assert store.origins == ["detected"]
    assert {row["source"] for row in store.vacancies.values()} == {"workable"}


async def test_dead_linked_board_falls_back_to_probing(store: Store, mock_http) -> None:
    # OakNorth's careers page still links a Lever board that has gone.
    def handler(request: httpx.Request) -> httpx.Response:
        url = f"{request.url.host}{request.url.path}"
        if request.url.host == "oaknorth.co.uk":
            body = '<a href="https://jobs.lever.co/oaknorth.ai">Jobs</a>'
            return httpx.Response(200, text=body)
        if url == "api.ashbyhq.com/posting-api/job-board/oaknorth":
            return httpx.Response(200, json=load_fixture("ashby_jobs.json"))
        if url == "jobs.ashbyhq.com/oaknorth":
            return httpx.Response(200, text=ashby_page("https://oaknorth.co.uk/"))
        return httpx.Response(404)

    mock_http(handler)
    oaknorth = company(
        name="OakNorth",
        domain="oaknorth.co.uk",
        ats_provider=None,
        ats_board=None,
        careers_url="https://oaknorth.co.uk/careers",
    )
    counts = await refresh.refresh_company(None, ORG, oaknorth)
    assert counts["board_rejected"] == 1 and counts["probed"] == 1
    assert counts["fetched"] == 1
    assert store.ats == [(oaknorth["id"], "ashby", "oaknorth")]


async def test_subsidiary_board_is_skipped_for_the_companys_own(
    store: Store, mock_http
) -> None:
    # Multiverse's page links StackFuel's board first, then its own.
    def handler(request: httpx.Request) -> httpx.Response:
        url = f"{request.url.host}{request.url.path}"
        if request.url.host == "multiverse.io":
            body = (
                '<a href="https://jobs.ashbyhq.com/stackfuel">Berlin</a>'
                '<a href="https://jobs.ashbyhq.com/multiverse">London</a>'
            )
            return httpx.Response(200, text=body)
        if url.startswith("api.ashbyhq.com/posting-api/job-board/"):
            return httpx.Response(200, json=load_fixture("ashby_jobs.json"))
        if url == "jobs.ashbyhq.com/stackfuel":
            return httpx.Response(200, text=ashby_page("https://stackfuel.com/"))
        if url == "jobs.ashbyhq.com/multiverse":
            return httpx.Response(200, text=ashby_page("https://multiverse.io"))
        if request.url.host == "stackfuel.com":
            return httpx.Response(200, text="<p>StackFuel</p>")
        return httpx.Response(404)

    mock_http(handler)
    multiverse = company(
        name="Multiverse",
        domain="multiverse.io",
        ats_provider=None,
        ats_board=None,
        careers_url="https://multiverse.io/careers",
    )
    counts = await refresh.refresh_company(None, ORG, multiverse)
    assert counts["board_rejected"] == 1 and "probed" not in counts
    assert store.ats == [(multiverse["id"], "ashby", "multiverse")]


async def test_rejected_board_still_counted_when_nothing_found(
    store: Store, mock_http
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "acme.com":
            body = '<a href="https://jobs.lever.co/gone">Jobs</a>'
            return httpx.Response(200, text=body)
        return httpx.Response(404)

    mock_http(handler)
    counts = await refresh.refresh_company(None, ORG, acme_without_board())
    assert counts == {"board_rejected": 1, "no_ats": 1, "jobs_seen": 0, "closed": 0}
    assert store.ats == []


def test_summary_names_the_skip_not_how_a_board_was_looked_for() -> None:
    assert refresh.summary({"board_rejected": 1, "no_careers_url": 1}) == (
        "no careers url"
    )


@pytest.mark.parametrize(
    ("closed", "expected"), [(0, "no ats"), (2, "no ats, 2 closed")]
)
def test_summary_says_no_ats_when_the_careers_page_had_no_postings(
    closed: int, expected: str
) -> None:
    counts = {"no_ats": 1, "jobs_seen": 0, "closed": closed}
    assert refresh.summary(counts) == expected


def lever_gone_then(page: str):
    # Acme's saved Lever board has gone from both hosts; its careers page
    # serves the given body, and Greenhouse serves the "acme" board.
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "acme.com":
            return httpx.Response(200, text=page)
        if path == "/v1/boards/acme":
            return httpx.Response(200, json={"name": "Acme"})
        if path == "/v1/boards/acme/jobs":
            return httpx.Response(200, json=load_fixture("greenhouse_jobs.json"))
        return httpx.Response(404)

    return handler


def acme_on_lever(**values: Any) -> dict[str, Any]:
    defaults = {
        "name": "Acme",
        "domain": "acme.com",
        "ats_provider": "lever",
        "ats_board": "acme-old",
        "ats_origin": "detected",
        "careers_url": "https://acme.com/careers",
    }
    return company(**defaults | values)


async def test_gone_board_is_cleared_and_found_again(store: Store, mock_http) -> None:
    # Acme moved from Lever to Greenhouse; its careers page now links the new one.
    mock_http(lever_gone_then('<a href="https://boards.greenhouse.io/acme">Jobs</a>'))
    acme = acme_on_lever()
    counts = await refresh.refresh_company(None, ORG, acme)
    assert counts == {
        "board_gone": 1,
        "fetched": 1,
        "jobs_seen": 2,
        "new": 2,
        "closed": 0,
    }
    assert store.cleared == [acme["id"]]
    assert store.ats == [(acme["id"], "greenhouse", "acme")]
    assert store.origins == ["detected"]


async def test_gone_board_with_no_replacement_closes_its_roles(
    store: Store, mock_http
) -> None:
    jobs = await fixture_jobs(mock_http)
    acme = acme_on_lever(careers_url=None, name="Nobody", domain="nobody.example")
    await refresh.sync_company(None, ORG, acme["id"], jobs)

    mock_http(lambda req: httpx.Response(404))
    counts = await refresh.refresh_company(None, ORG, acme)
    assert counts["board_gone"] == 1 and counts["no_careers_url"] == 1
    assert counts["closed"] == 2
    assert all(v["status"] == "closed" for v in store.vacancies.values())
    assert store.cleared == [acme["id"]]


async def test_consultants_board_is_kept_when_it_404s(store: Store, mock_http) -> None:
    mock_http(lever_gone_then('<a href="https://boards.greenhouse.io/acme">Jobs</a>'))
    counts = await refresh.refresh_company(
        None, ORG, acme_on_lever(ats_origin="consultant")
    )
    assert counts == {"fetch_failures": 1}
    assert store.cleared == [] and store.ats == []


def careers_site(pages: list[str]):
    # Acme's careers page serves each body in turn; every ATS probe is a 404.
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "acme.com":
            return httpx.Response(200, text=pages[0])
        return httpx.Response(404)

    return handler


def acme_without_board() -> dict[str, Any]:
    return company(
        name="Acme",
        domain="acme.com",
        ats_provider=None,
        ats_board=None,
        careers_url="https://acme.com/careers",
    )


async def test_reads_json_ld_when_no_board(store: Store, mock_http) -> None:
    pages = [(FIXTURES / "careers_jsonld.html").read_text()]
    mock_http(careers_site(pages))
    acme = acme_without_board()
    counts = await refresh.refresh_company(None, ORG, acme)
    assert counts == {"careers_page": 1, "jobs_seen": 2, "new": 2, "closed": 0}
    assert {v["source"] for v in store.vacancies.values()} == {"careers_page"}
    assert all(v["status"] == "verified_live" for v in store.vacancies.values())
    assert store.ats == []

    # The page loads without its postings: they have left, so they close.
    pages[0] = "<html><body>No openings</body></html>"
    counts = await refresh.refresh_company(None, ORG, acme)
    assert counts == {"no_ats": 1, "jobs_seen": 0, "closed": 2}


async def test_careers_page_that_fails_closes_nothing(store: Store, mock_http) -> None:
    pages = [(FIXTURES / "careers_jsonld.html").read_text()]
    mock_http(careers_site(pages))
    acme = acme_without_board()
    await refresh.refresh_company(None, ORG, acme)
    mock_http(lambda req: httpx.Response(503))
    assert await refresh.refresh_company(None, ORG, acme) == {"fetch_failures": 1}
    assert all(v["status"] == "verified_live" for v in store.vacancies.values())


async def test_finds_saves_and_reads_the_careers_page(store: Store, mock_http) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "acme.com" and request.url.path in ("", "/"):
            return httpx.Response(200, text='<a href="/careers">Careers</a>')
        if request.url.host == "acme.com":
            return httpx.Response(
                200, text='<a href="https://boards.greenhouse.io/acme">Jobs</a>'
            )
        return httpx.Response(200, json={"jobs": [], "meta": {"total": 0}})

    seen = mock_http(handler)
    acme = company(name="Acme", domain="acme.com", ats_provider=None, ats_board=None)
    counts = await refresh.refresh_company(None, ORG, acme)

    assert counts == {"careers_found": 1, "fetched": 1, "jobs_seen": 0, "closed": 0}
    assert store.careers == [(acme["id"], "https://acme.com/careers")]
    # The board came from the careers page it found, not from probing.
    assert store.ats == [(acme["id"], "greenhouse", "acme")]
    assert store.origins == ["detected"]
    assert "https://acme.com/careers" in [str(r.url) for r in seen]


async def test_stored_careers_url_skips_the_lookup(store: Store, mock_http) -> None:
    seen = mock_http(lambda req: httpx.Response(200, text="<p>No jobs board here</p>"))
    acme = company(
        domain="acme.com",
        ats_provider=None,
        ats_board=None,
        careers_url="https://acme.com/work",
    )
    await refresh.refresh_company(None, ORG, acme)

    assert store.careers == []
    assert "https://acme.com" not in [str(r.url) for r in seen]
