from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.companies.discovery import preview_queries


class FakeConn:
    def __init__(self) -> None:
        self.sql: list[str] = []
        self.params: list[dict] = []
        self.rowcount = 3

    async def execute(self, stmt: Any) -> "FakeConn":
        compiled = stmt.compile(dialect=postgresql.dialect())
        self.sql.append(str(compiled))
        self.params.append(compiled.params)
        return self


async def test_delete_expired_filters_by_org_project_and_age() -> None:
    conn = FakeConn()
    org, project = uuid4(), uuid4()
    before = datetime(2026, 11, 21, 12, tzinfo=UTC)
    deleted = await preview_queries.delete_expired(conn, org, project, before)

    assert deleted == 3
    [sql] = conn.sql
    assert sql.startswith("DELETE FROM discovery_previews")
    assert "discovery_previews.org_id = " in sql
    assert "discovery_previews.project_id = " in sql
    assert "discovery_previews.created_at < " in sql
    assert set(conn.params[0].values()) == {org, project, before}
