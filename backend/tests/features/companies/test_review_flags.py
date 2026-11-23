from typing import Any
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.companies import queries

ORG = uuid4()


class FakeConn:
    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, stmt: Any) -> Any:
        self.sql.append(str(stmt.compile(dialect=postgresql.dialect())))
        return self


async def test_review_flags_append_and_filter_by_org() -> None:
    conn = FakeConn()
    flag = {
        "code": "possible_duplicate",
        "detail": "d",
        "values": {},
        "source_urls": [],
    }
    await queries.add_review_flags(conn, ORG, uuid4(), uuid4(), [flag])
    [sql] = conn.sql
    assert "project_companies.review_flags || " in sql
    assert "project_companies.org_id = " in sql


async def test_no_flags_skip_the_database() -> None:
    conn = FakeConn()
    await queries.add_review_flags(conn, ORG, uuid4(), uuid4(), [])
    assert conn.sql == []
