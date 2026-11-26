from typing import Any
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.contacts import queries
from app.features.exclusions import queries as exclusion_queries

ORG = uuid4()


class FakeResult:
    def __init__(self) -> None:
        self.rowcount = 0

    def mappings(self) -> "FakeResult":
        return self

    def first(self) -> None:
        return None

    def scalar_one_or_none(self) -> None:
        return None

    def __iter__(self):
        return iter([])


class FakeConn:
    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, stmt: Any) -> FakeResult:
        self.sql.append(str(stmt.compile(dialect=postgresql.dialect())))
        return FakeResult()


async def test_every_query_filters_by_org() -> None:
    conn = FakeConn()
    await queries.list_company_contacts(conn, ORG, uuid4())
    await queries.get_contact(conn, ORG, uuid4())
    await queries.opportunities_with_contact(conn, ORG, uuid4())
    await queries.delete_contact(conn, ORG, uuid4())
    for sql in conn.sql:
        assert "org_id = " in sql, sql
    assert "opportunities.contact_id = " in conn.sql[2]


async def test_upsert_refreshes_a_repeat_at_the_same_company() -> None:
    conn = FakeConn()
    person = {
        "full_name": "A B",
        "job_title": "CEO",
        "email": "a@acme.example",
        "provider_ref": "r",
    }
    await queries.upsert_contacts(conn, ORG, uuid4(), [person], "fake", uuid4())
    [sql] = conn.sql
    assert "ON CONFLICT (company_id, email) DO UPDATE" in sql
    assert "WHERE contacts.org_id = " in sql
    assert await queries.upsert_contacts(conn, ORG, uuid4(), [], "fake", uuid4()) == []
    assert len(conn.sql) == 1


async def test_blocking_exclusion_only_asks_for_the_given_categories() -> None:
    conn = FakeConn()
    result = await exclusion_queries.blocking_exclusion(
        conn, ORG, "acme.example", "Acme", ("do_not_contact", "restricted")
    )
    assert result is None
    [sql] = conn.sql
    assert "exclusions.category IN" in sql and "exclusions.org_id = " in sql
    assert "lower(exclusions.value) = " in sql
