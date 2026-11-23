from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.spend import queries

ORG = uuid4()


class FakeConn:
    def __init__(self, row: dict | None = None, scalar: Any = 0) -> None:
        self.sql: list[str] = []
        self.params: list[dict] = []
        self.row = row
        self.scalar = scalar

    async def execute(self, stmt: Any) -> Any:
        compiled = stmt.compile(dialect=postgresql.dialect())
        self.sql.append(str(compiled))
        self.params.append(compiled.params)
        return self

    def mappings(self) -> "FakeConn":
        return self

    def one(self) -> dict:
        return self.row or {}

    def first(self) -> dict | None:
        return self.row

    def scalar_one(self) -> Any:
        return self.scalar

    def scalar_one_or_none(self) -> Any:
        return self.scalar

    def all(self) -> list[dict]:
        return [self.row] if self.row else []


def test_month_start_is_uk_midnight_on_the_first() -> None:
    # 1 Jul 00:30 in London (BST) is still 30 Jun in UTC.
    summer = datetime(2026, 6, 30, 23, 30, tzinfo=UTC)
    assert queries.month_start(summer) == datetime(2026, 6, 30, 23, 0, tzinfo=UTC)
    winter = datetime(2026, 11, 21, 22, 0, tzinfo=UTC)
    assert queries.month_start(winter) == datetime(2026, 11, 1, 0, 0, tzinfo=UTC)


async def test_record_call_starts_at_the_estimate() -> None:
    conn = FakeConn(row={"id": uuid4()})
    await queries.record_call(
        conn,
        ORG,
        kind="webset_search",
        status="created",
        estimate_dollars=1.5,
        exa_id="wsearch_1",
        units={"count": 30},
    )
    [params] = conn.params
    assert params["org_id"] == ORG
    assert params["cost_dollars"] == 1.5
    assert params["cost_source"] == "estimate"
    assert params["units"] == {"count": 30}


async def test_finish_call_takes_exa_cost_when_reported() -> None:
    conn = FakeConn()
    await queries.finish_call(
        conn, ORG, uuid4(), status="completed", cost_dollars=1.126, units={"found": 27}
    )
    await queries.finish_call(conn, ORG, uuid4(), status="canceled", cost_dollars=None)
    reported, missing = conn.params
    assert reported["cost_dollars"] == 1.126
    assert reported["cost_source"] == "exa"
    assert "cost_dollars" not in missing and "cost_source" not in missing
    assert all("exa_calls.org_id = " in sql for sql in conn.sql)
    assert "exa_calls.units || " in conn.sql[0]


async def test_reads_filter_by_org() -> None:
    conn = FakeConn(scalar=4.25)
    await queries.find_run_call(conn, ORG, uuid4(), "webset_search")
    spent = await queries.month_spend(conn, ORG, datetime(2026, 11, 21, tzinfo=UTC))
    assert spent == 4.25
    assert all("exa_calls.org_id = " in sql for sql in conn.sql)
    assert "ORDER BY exa_calls.created_at DESC" in conn.sql[0]
    assert conn.params[1]["created_at_1"] == datetime(2026, 11, 1, tzinfo=UTC)


async def test_find_import_matches_hash_for_the_project() -> None:
    conn = FakeConn()
    await queries.find_import(
        conn, ORG, uuid4(), "abc", datetime(2026, 11, 14, tzinfo=UTC)
    )
    [sql] = conn.sql
    assert "exa_calls.org_id = " in sql and "exa_calls.project_id = " in sql
    assert "exa_calls.units ->> " in sql


async def test_monthly_cap_is_the_org_figure_or_the_default() -> None:
    assert await queries.monthly_cap(FakeConn(scalar=None), ORG) == 15.0
    saved = FakeConn(scalar=Decimal("5.00"))
    assert await queries.monthly_cap(saved, ORG) == 5.0
    assert "org_settings.org_id = " in saved.sql[0]


async def test_save_monthly_cap_upserts_only_the_cap() -> None:
    conn = FakeConn()
    await queries.save_monthly_cap(conn, ORG, uuid4(), 5.0)
    sql = conn.sql[0]
    assert "ON CONFLICT (org_id) DO UPDATE SET exa_monthly_budget_dollars" in sql
    assert "discovery_frequency" not in sql.split("DO UPDATE")[1]
    assert conn.params[0]["org_id"] == ORG


async def test_breakdown_and_recent_calls_filter_by_org() -> None:
    row = {
        "kind": "search",
        "project_id": None,
        "project_name": None,
        "cost_source": "exa",
        "calls": 2,
        "dollars": Decimal("0.28"),
        "cost_dollars": Decimal("0.14"),
    }
    conn = FakeConn(row=row)
    [line] = await queries.month_breakdown(
        conn, ORG, datetime(2026, 11, 22, tzinfo=UTC)
    )
    assert line["dollars"] == 0.28
    [call] = await queries.recent_calls(conn, ORG)
    assert call["cost_dollars"] == 0.14
    assert all("exa_calls.org_id = " in sql for sql in conn.sql)
    # Project names only from the call's own org.
    assert all("projects.org_id = exa_calls.org_id" in sql for sql in conn.sql)
    assert "GROUP BY exa_calls.kind" in conn.sql[0]
    assert "LIMIT" in conn.sql[1]
