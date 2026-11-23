from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.signals import queries

ORG = uuid4()
NOW = datetime(2026, 11, 9, tzinfo=UTC)


class FakeConn:
    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, stmt: Any) -> Any:
        self.sql.append(str(stmt.compile(dialect=postgresql.dialect())))
        return self

    def mappings(self) -> list:
        return []

    def all(self) -> list:
        return []

    def __iter__(self):
        return iter([])


async def test_default_selection_is_monitored_and_least_recent_first() -> None:
    conn = FakeConn()
    await queries.list_companies_to_check(conn, ORG, uuid4(), None)
    [sql] = conn.sql
    assert "project_companies.org_id = " in sql and "companies.org_id = " in sql
    assert "project_companies.status IN" in sql
    assert "signals_checked_at ASC NULLS FIRST" in sql


async def test_named_selection_skips_excluded_and_archived() -> None:
    conn = FakeConn()
    await queries.list_companies_to_check(conn, ORG, uuid4(), [uuid4()])
    [sql] = conn.sql
    assert "companies.id IN" in sql and "NOT IN" in sql


async def test_signal_reads_filter_by_org() -> None:
    conn = FakeConn()
    await queries.list_signals_since(conn, ORG, [uuid4()], NOW)
    await queries.list_recent_signals(conn, ORG, [uuid4()], NOW, 3)
    await queries.list_company_signals(conn, ORG, uuid4())
    await queries.evidence_ids(conn, ORG, uuid4(), ["https://a.example.com/"])
    assert len(conn.sql) == 4
    assert all(".org_id = " in sql for sql in conn.sql)
    assert "row_number() OVER (PARTITION BY company_signals.company_id" in conn.sql[1]


async def test_empty_inputs_skip_the_database() -> None:
    conn = FakeConn()
    assert await queries.list_signals_since(conn, ORG, [], NOW) == {}
    assert await queries.list_recent_signals(conn, ORG, [], NOW, 3) == {}
    assert await queries.evidence_ids(conn, ORG, uuid4(), []) == {}
    assert await queries.add_signals(conn, ORG, uuid4(), []) == 0
    assert conn.sql == []


async def test_add_signals_skips_repeats_and_mark_checked_filters_org() -> None:
    conn = FakeConn()
    item = {
        "kind": "funding",
        "summary": "Raised.",
        "published_at": NOW,
        "source_url": "https://a.example.com/",
        "evidence_id": None,
    }
    await queries.add_signals(conn, ORG, uuid4(), [item, item])
    await queries.mark_checked(conn, ORG, uuid4(), NOW)
    assert "ON CONFLICT (company_id, kind, source_url) DO NOTHING" in conn.sql[0]
    assert "companies.org_id = " in conn.sql[1]


async def test_project_signals_count_relevant_open_roles_in_the_org() -> None:
    conn = FakeConn()
    await queries.list_project_signals(conn, ORG, uuid4(), NOW, None, False, 50, 500)
    [sql] = conn.sql
    for table in ("company_signals", "companies", "project_companies"):
        assert f"{table}.org_id = " in sql
    assert "project_vacancies.org_id = " in sql and "vacancies.org_id = " in sql
    # Excluded and archived companies stay out of the feed.
    assert "project_companies.status NOT IN" in sql
    # Relevant: open, at or above the threshold, not dismissed.
    assert "vacancies.status IN" in sql
    assert "project_vacancies.relevance_score >= " in sql
    assert "project_vacancies.review_status != " in sql
    assert "company_signals.published_at >= " in sql
    assert "ORDER BY company_signals.published_at DESC" in sql
    assert "LIMIT" in sql
    assert "company_signals.kind = " not in sql


async def test_project_signals_filter_by_kind_and_missing_roles() -> None:
    conn = FakeConn()
    await queries.list_project_signals(
        conn, ORG, uuid4(), NOW, "funding", True, 50, 500
    )
    [sql] = conn.sql
    assert "company_signals.kind = " in sql
    # The role count must be zero: the pre-vacancy leads.
    assert ") = 0" in sql
