from typing import Any
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.exclusions import queries

ORG = uuid4()


class FakeConn:
    def __init__(self, rows: list[tuple[str, str]]) -> None:
        self.rows = rows
        self.sql: list[str] = []

    async def execute(self, stmt: Any) -> "FakeConn":
        self.sql.append(str(stmt.compile(dialect=postgresql.dialect())))
        return self

    def all(self) -> list[tuple[str, str]]:
        return self.rows


async def test_find_excluded_splits_domains_and_names() -> None:
    conn = FakeConn([("domain", "acme.com"), ("company", "Globex Ltd")])
    domains, names = await queries.find_excluded(
        conn, ORG, {"acme.com", "x.com"}, {"GLOBEX LTD", "Initech"}
    )
    assert (domains, names) == ({"acme.com"}, {"globex ltd"})
    sql = conn.sql[0]
    assert "exclusions.org_id = " in sql
    assert "lower(exclusions.value) IN" in sql


async def test_find_excluded_skips_query_when_empty() -> None:
    conn = FakeConn([])
    assert await queries.find_excluded(conn, ORG, set(), set()) == (set(), set())
    assert conn.sql == []
