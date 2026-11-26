from typing import Any
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.opportunities import queries

ORG = uuid4()


class FakeResult:
    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows

    def mappings(self) -> "FakeResult":
        return self

    def first(self) -> dict | None:
        return self.rows[0] if self.rows else None

    def scalar_one_or_none(self) -> Any:
        return next(iter(self.rows[0].values())) if self.rows else None

    def __iter__(self):
        return iter(self.rows)


class FakeConn:
    """Records compiled SQL so tests can check org filters and conflicts."""

    def __init__(self, rows: list[dict] | None = None) -> None:
        self.rows = rows or []
        self.sql: list[str] = []
        self.params: list[dict] = []

    async def execute(self, stmt: Any) -> FakeResult:
        compiled = stmt.compile(dialect=postgresql.dialect())
        self.sql.append(str(compiled))
        self.params.append(compiled.params)
        return FakeResult(self.rows)


def org_filters(sql: str) -> list[str]:
    tables = ("opportunities", "companies", "vacancies", "company_signals")
    return [t for t in tables if f"{t}.org_id = " not in sql]


async def test_list_filters_every_table_by_org() -> None:
    conn = FakeConn()
    await queries.list_project_opportunities(conn, ORG, uuid4())
    [sql] = conn.sql
    assert org_filters(sql) == []
    assert (
        "LEFT OUTER JOIN vacancies" in sql and "LEFT OUTER JOIN company_signals" in sql
    )
    assert "ORDER BY opportunities.created_at DESC" in sql
    assert ORG in conn.params[0].values()


async def test_get_and_find_filter_by_org() -> None:
    conn = FakeConn()
    assert await queries.get_opportunity(conn, ORG, uuid4()) is None
    await queries.find_opportunity(conn, ORG, uuid4(), None, uuid4())
    get_sql, find_sql = conn.sql
    assert org_filters(get_sql) == [] and org_filters(find_sql) == []
    assert "opportunities.signal_id = " in find_sql
    assert "opportunities.vacancy_id = " not in find_sql


async def test_insert_does_nothing_on_a_repeat() -> None:
    conn = FakeConn()
    assert await queries.insert_opportunity(conn, ORG, {"project_id": uuid4()}) is None
    [sql] = conn.sql
    assert "ON CONFLICT DO NOTHING" in sql
    assert conn.params[0]["org_id"] == ORG


async def test_update_and_events_filter_by_org() -> None:
    conn = FakeConn()
    await queries.update_opportunity(conn, ORG, uuid4(), {"stage": "won"})
    await queries.list_events(conn, ORG, uuid4())
    update_sql, events_sql = conn.sql
    assert "WHERE opportunities.org_id = " in update_sql
    assert "updated_at=now()" in update_sql
    assert "opportunity_events.org_id = " in events_sql
    # The actor's name comes from a profile in the same org only.
    assert "profiles.org_id = " in events_sql
    assert "ORDER BY opportunity_events.created_at, opportunity_events.id" in events_sql
