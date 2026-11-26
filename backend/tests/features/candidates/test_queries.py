from typing import Any
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.candidates import queries

ORG = uuid4()


class FakeResult:
    def mappings(self) -> "FakeResult":
        return self

    def first(self) -> None:
        return None

    def scalar_one(self) -> Any:
        return uuid4()

    def __iter__(self):
        return iter([])


class FakeConn:
    def __init__(self) -> None:
        self.sql: list[str] = []
        self.params: list[dict] = []

    async def execute(self, stmt: Any) -> FakeResult:
        compiled = stmt.compile(dialect=postgresql.dialect())
        self.sql.append(str(compiled))
        self.params.append(compiled.params)
        return FakeResult()


async def test_every_query_filters_by_org() -> None:
    conn = FakeConn()
    await queries.list_candidates(conn, ORG, "archived")
    await queries.get_candidate(conn, ORG, uuid4())
    await queries.update_candidate(conn, ORG, uuid4(), {"status": "archived"})
    for sql in conn.sql:
        assert "candidates.org_id = " in sql, sql
    assert "candidates.status = " in conn.sql[0]
    assert "updated_at=now()" in conn.sql[2]


async def test_create_stamps_org_and_creator() -> None:
    conn = FakeConn()
    creator = uuid4()
    await queries.create_candidate(conn, ORG, creator, {"headline": "x"})
    assert conn.params[0]["org_id"] == ORG and conn.params[0]["created_by"] == creator
