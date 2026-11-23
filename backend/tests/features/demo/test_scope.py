from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.config import get_settings
from app.features.runs.queries import claim_next_run
from app.features.schedules.queries import (
    list_company_schedules,
    list_project_schedules,
)


class FakeResult:
    def mappings(self) -> "FakeResult":
        return self

    def first(self) -> None:
        return None

    def __iter__(self):
        return iter([])


class FakeConn:
    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, stmt: Any) -> FakeResult:
        compiled = stmt.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
        self.sql.append(str(compiled))
        return FakeResult()


@pytest.mark.parametrize(("mode", "demo"), [("off", "false"), ("replay", "true")])
async def test_cross_org_queries_serve_only_orgs_of_the_mode(
    monkeypatch: pytest.MonkeyPatch, mode: str, demo: str
) -> None:
    monkeypatch.setattr(get_settings(), "demo_mode", mode)
    conn = FakeConn()
    await claim_next_run(conn)
    await list_project_schedules(conn)
    await list_company_schedules(conn)
    assert len(conn.sql) == 3
    for sql in conn.sql:
        assert f"organisations.is_demo IS {demo}" in sql


async def test_one_org_schedule_checks_are_not_filtered_by_mode() -> None:
    # The Activity page's "check now" names its own org; the mode filter is
    # only for the worker's sweep across orgs.
    conn = FakeConn()
    org_id = uuid4()
    await list_project_schedules(conn, org_id)
    await list_company_schedules(conn, org_id)
    assert all("is_demo" not in sql for sql in conn.sql)
    assert all(str(org_id).replace("-", "") in sql.replace("-", "") for sql in conn.sql)
