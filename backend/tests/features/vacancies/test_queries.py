from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.features.companies import queries as company_queries
from app.features.vacancies import queries

ORG = uuid4()
COMPANY = uuid4()


class FakeConn:
    """Records compiled SQL; every execute returns the next list of rows."""

    def __init__(self, results: list[list[dict]] | None = None) -> None:
        self.results = results or []
        self.sql: list[str] = []
        self.params: list[dict] = []

    async def execute(self, stmt: Any) -> "FakeConn":
        compiled = stmt.compile(dialect=postgresql.dialect())
        self.sql.append(str(compiled))
        self.params.append(compiled.params)
        self.rows = self.results.pop(0) if self.results else []
        return self

    def mappings(self) -> list[dict]:
        return self.rows

    def __iter__(self):
        return iter(self.rows)


def job(job_id: str) -> dict:
    return {
        "source": "greenhouse",
        "source_job_id": job_id,
        "url": f"https://example.com/{job_id}",
        "title": "CFO",
        "location": "London",
        "workplace_model": None,
        "employment_type": None,
        "posted_at": None,
        "closes_at": None,
        "description_extract": None,
        "seniority": "executive",
    }


async def test_upsert_conflicts_on_source_job_and_reopens() -> None:
    vacancy_id = uuid4()
    conn = FakeConn(
        [[{"id": vacancy_id, "source": "greenhouse", "source_job_id": "1"}]]
    )
    ids = await queries.upsert_vacancies(conn, ORG, COMPANY, [job("1")])
    assert ids == {("greenhouse", "1"): vacancy_id}
    sql = conn.sql[0]
    assert "ON CONFLICT (company_id, source, source_job_id) DO UPDATE" in sql
    on_conflict = sql.split("DO UPDATE")[1]
    assert "status = " in on_conflict
    assert "last_verified_at = now()" in on_conflict
    # changed_at only moves when a tracked field really differs.
    assert "CASE WHEN (vacancies.title IS DISTINCT FROM excluded.title" in on_conflict
    # A closing date is stored but never counts as a change.
    assert "closes_at = excluded.closes_at" in on_conflict
    assert "DISTINCT FROM excluded.closes_at" not in on_conflict
    assert "verified_live" in conn.params[0].values()


async def test_upsert_splits_big_boards() -> None:
    conn = FakeConn()
    jobs = [job(str(n)) for n in range(queries.CHUNK + 1)]
    await queries.upsert_vacancies(conn, ORG, COMPANY, jobs)
    assert len(conn.sql) == 2


async def test_close_filters_by_org_and_skips_empty() -> None:
    conn = FakeConn()
    await queries.close_vacancies(conn, ORG, [])
    assert conn.sql == []
    await queries.close_vacancies(conn, ORG, [uuid4()])
    assert "vacancies.org_id = " in conn.sql[0]
    assert "closed" in conn.params[0].values()


async def test_events_carry_org_id() -> None:
    conn = FakeConn()
    await queries.add_vacancy_events(
        conn, ORG, [{"vacancy_id": uuid4(), "kind": "first_seen"}]
    )
    assert ORG in conn.params[0].values()


async def test_monitored_companies_filter_by_org_and_status() -> None:
    conn = FakeConn()
    await queries.list_monitored_companies(conn, ORG, uuid4())
    sql = conn.sql[0]
    assert "project_companies.org_id = " in sql
    assert "companies.org_id = " in sql
    assert "project_companies.status IN" in sql


async def test_set_company_ats_only_fills_blank() -> None:
    conn = FakeConn()
    await company_queries.set_company_ats(conn, ORG, COMPANY, "lever", "acme", "probed")
    assert "companies.ats_provider IS NULL" in conn.sql[0]
    assert "companies.org_id = " in conn.sql[0]
    assert conn.params[0]["ats_origin"] == "probed"


async def test_clear_company_ats_never_clears_a_consultants_board() -> None:
    conn = FakeConn()
    await company_queries.clear_company_ats(conn, ORG, COMPANY)
    assert "companies.ats_origin IS DISTINCT FROM " in conn.sql[0]
    assert "companies.org_id = " in conn.sql[0]


async def test_update_company_ats_marks_a_consultants_board() -> None:
    conn = FakeConn()
    await company_queries.update_company_ats(conn, ORG, COMPANY, "ashby", "acme")
    await company_queries.update_company_ats(conn, ORG, COMPANY, None, None)
    assert [p["ats_origin"] for p in conn.params] == ["consultant", None]


async def test_scoring_candidates_are_unscored_or_changed_live_roles() -> None:
    conn = FakeConn()
    await queries.list_scoring_candidates(conn, ORG, uuid4())
    sql = conn.sql[0]
    assert "LEFT OUTER JOIN project_vacancies" in sql
    assert "project_vacancies.vacancy_id IS NULL" in sql
    assert "vacancies.changed_at > project_vacancies.scored_at" in sql
    # Roles scored without the current parts (no role_fit) are rescored.
    assert "NOT ((project_vacancies.score_dimensions @> " in sql
    assert conn.params[0]["score_dimensions_1"] == [{"dimension": "role_fit"}]
    # Search roles too, but not duplicates (slice 19).
    assert "vacancies.source = " in sql and "vacancies.duplicate_of IS NULL" in sql
    # A news signal found after the score brings the role back, in this org only.
    assert "EXISTS (SELECT * \nFROM company_signals" in sql
    assert "company_signals.created_at > project_vacancies.scored_at" in sql
    assert "company_signals.published_at >= " in sql
    assert "company_signals.org_id = " in sql
    assert "vacancies.status = " in sql
    assert "vacancies.org_id = " in sql
    assert "project_companies.org_id = " in sql


async def test_rescore_keeps_review_fields() -> None:
    conn = FakeConn()
    row = {"vacancy_id": uuid4(), "relevance_score": 70, "score_reasons": []}
    await queries.upsert_project_vacancies(conn, ORG, uuid4(), [row])
    on_conflict = conn.sql[0].split("DO UPDATE")[1]
    assert "relevance_score = excluded.relevance_score" in on_conflict
    assert "score_dimensions = excluded.score_dimensions" in on_conflict
    # A row with no dimensions (a manual role) stores an empty list.
    assert conn.params[0]["score_dimensions_m0"] == []
    assert "review_status" not in on_conflict
    assert "own_role" not in on_conflict


async def test_upsert_never_touches_corrections() -> None:
    # A refresh writes feed values only, so consultant corrections survive it.
    conn = FakeConn([[]])
    await queries.upsert_vacancies(conn, ORG, COMPANY, [job("1")])
    assert "corrections" not in conn.sql[0]


async def test_update_vacancy_moves_changed_at() -> None:
    conn = FakeConn()
    await queries.update_vacancy(conn, ORG, uuid4(), {"title": "CFO"}, "closed")
    sql = conn.sql[0]
    assert "vacancies.org_id = " in sql
    assert "changed_at=now()" in sql
    assert "closed" in conn.params[0].values()


async def test_open_filter_lists_live_possibly_live_and_unverified() -> None:
    conn = FakeConn()
    await queries.list_project_vacancies(conn, ORG, uuid4(), 50, "open")
    assert "vacancies.status IN" in conn.sql[0]
    assert ["verified_live", "possibly_live", "unverified"] in conn.params[0].values()
    # Search roles repeating another role never show in a project.
    assert "vacancies.duplicate_of IS NULL" in conn.sql[0]
    assert "vacancies.source = " not in conn.sql[0]
    assert "vacancies.source != " not in conn.sql[0]


@pytest.mark.parametrize(("source", "op"), [("confirmed", "!="), ("search", "=")])
async def test_source_filter(source: str, op: str) -> None:
    conn = FakeConn()
    await queries.list_project_vacancies(conn, ORG, uuid4(), 50, None, None, source)
    assert f"vacancies.source {op} " in conn.sql[0]
    assert "search" in conn.params[0].values()


async def test_company_vacancies_for_project_left_join_its_scores() -> None:
    conn = FakeConn()
    await queries.list_company_vacancies_for_project(
        conn, ORG, COMPANY, uuid4(), "verified_live"
    )
    sql = conn.sql[0]
    assert "LEFT OUTER JOIN project_vacancies" in sql
    assert "project_vacancies.project_id = " in sql
    assert "project_vacancies.org_id = " in sql
    assert "vacancies.org_id = " in sql
    assert "vacancies.status = " in sql


class OneRowConn(FakeConn):
    def mappings(self) -> "OneRowConn":
        return self

    def one(self) -> dict:
        return {"shown": 3, "ruled_out": 100, "below_threshold": 7}


async def test_project_counts_split_open_roles_at_the_threshold() -> None:
    conn = OneRowConn()
    counts = await queries.count_project_vacancies(conn, ORG, uuid4(), 50)
    assert counts == {"shown": 3, "ruled_out": 100, "below_threshold": 7}
    sql = conn.sql[0]
    # Ruled-out roles are told apart by the filter's reason (25 Nov review).
    assert "project_vacancies.score_reasons[" in sql
    assert any("Excluded by project filter" in str(v) for v in conn.params[0].values())
    assert "count(*) FILTER (WHERE project_vacancies.relevance_score >=" in sql
    assert "count(*) FILTER (WHERE project_vacancies.relevance_score <" in sql
    assert "vacancies.status IN" in sql
    assert "project_vacancies.org_id = " in sql
    assert "companies.org_id = " in sql
    assert 50 in conn.params[0].values()


async def test_search_roles_upsert_keeps_their_own_status_and_never_verifies() -> None:
    conn = FakeConn()
    row = {
        "source_job_id": "k",
        "url": "https://jobs.example.com/a",
        "title": "Head of Tax",
        "location": None,
        "workplace_model": None,
        "employment_type": None,
        "posted_at": None,
        "closes_at": None,
        "description_extract": None,
        "seniority": "director",
        "status": "unverified",
        "is_agency_ad": True,
    }
    await queries.upsert_search_roles(conn, ORG, uuid4(), [row])
    sql = conn.sql[0]
    assert "ON CONFLICT (company_id, source, source_job_id) DO UPDATE" in sql
    assert "status = excluded.status" in sql
    assert "last_seen_at" in sql
    assert "last_verified_at" not in sql


async def test_close_unseen_search_roles_filters_org_company_and_source() -> None:
    conn = FakeConn()
    await queries.close_unseen_search_roles(conn, ORG, uuid4(), datetime.now(UTC))
    sql = conn.sql[0]
    assert "vacancies.org_id = " in sql and "vacancies.company_id = " in sql
    assert "vacancies.source = " in sql
    assert "vacancies.last_seen_at < " in sql
