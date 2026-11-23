from typing import Any
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.companies import queries

ORG = uuid4()


class FakeResult:
    def __init__(self, row: dict | None) -> None:
        self.row = row

    def mappings(self) -> "FakeResult":
        return self

    def one(self) -> dict:
        return self.row or {}

    def first(self) -> dict | None:
        return self.row


class FakeConn:
    """Records compiled SQL so tests can check conflict handling and org filters."""

    def __init__(self, rows: list[dict | None]) -> None:
        self.rows = rows
        self.sql: list[str] = []
        self.params: list[dict] = []

    async def execute(self, stmt: Any) -> FakeResult:
        compiled = stmt.compile(dialect=postgresql.dialect())
        self.sql.append(str(compiled))
        self.params.append(compiled.params)
        return FakeResult(self.rows.pop(0))


async def test_upsert_fills_blanks_only() -> None:
    conn = FakeConn([None, {"id": uuid4(), "domain": "acme.com", "created": True}])
    values = {"name": "Acme", "domain": "acme.com", "sector": "Fintech"}
    company, created = await queries.upsert_company(conn, ORG, values)
    assert created is True
    assert "created" not in company
    lookup, upsert = conn.sql
    assert "companies.org_id = " in lookup and "company_aliases.org_id = " in lookup
    assert "ON CONFLICT (org_id, domain) DO UPDATE" in upsert
    assert "sector = coalesce(companies.sector, excluded.sector)" in upsert
    # The name a company was first saved with is never replaced on rerun.
    assert "name = " not in upsert.split("DO UPDATE", 1)[1]


async def test_upsert_through_alias_targets_main_domain() -> None:
    main = {"id": uuid4(), "domain": "acme.com"}
    conn = FakeConn([main, {**main, "created": False}])
    _, created = await queries.upsert_company(
        conn, ORG, {"name": "Acme Brand", "domain": "acmebrand.com"}
    )
    assert created is False
    # The insert uses acme.com, so it lands on the existing row.
    assert conn.params[1]["domain"] == "acme.com"


async def test_link_never_overwrites_existing() -> None:
    conn = FakeConn([None])
    added = await queries.link_project_company(conn, ORG, uuid4(), uuid4(), "ai", 70)
    assert added is False
    assert "ON CONFLICT (project_id, company_id) DO NOTHING" in conn.sql[0]


async def test_project_company_select_filters_by_org() -> None:
    sql = str(
        queries.project_company_select(ORG, uuid4()).compile(
            dialect=postgresql.dialect()
        )
    )
    assert "project_companies.org_id = " in sql
    assert "companies.org_id = " in sql


async def test_delete_alias_filters_by_org_and_company() -> None:
    conn = FakeConn([{"alias_domain": "acmepay.com", "kind": "brand"}])
    row = await queries.delete_alias(conn, ORG, uuid4(), "acmepay.com")
    assert row == {"alias_domain": "acmepay.com", "kind": "brand"}
    sql = conn.sql[0]
    assert "company_aliases.org_id = " in sql
    assert "company_aliases.company_id = " in sql
    assert "company_aliases.alias_domain = " in sql


class ManyResult:
    def __init__(self, rows: list) -> None:
        self.rows = rows

    def mappings(self) -> list:
        return self.rows

    def scalars(self) -> list:
        return self.rows

    def all(self) -> list:
        return self.rows


class ManyConn(FakeConn):
    async def execute(self, stmt: Any) -> ManyResult:  # type: ignore[override]
        compiled = stmt.compile(dialect=postgresql.dialect())
        self.sql.append(str(compiled))
        self.params.append(compiled.params)
        return ManyResult(self.rows.pop(0) if self.rows else [])


async def test_find_by_domains_maps_main_and_alias() -> None:
    company = {col: None for col in queries.companies.c.keys()}
    company |= {"id": uuid4(), "domain": "acme.com"}
    conn = ManyConn(
        [[{**company, "alias_domain": None}, {**company, "alias_domain": "acme.io"}]]
    )
    found = await queries.find_companies_by_domains(
        conn, ORG, ["acme.com", "acme.io", "other.com"]
    )
    assert set(found) == {"acme.com", "acme.io"}
    assert found["acme.io"]["domain"] == "acme.com"
    assert "alias_domain" not in found["acme.io"]
    sql = conn.sql[0]
    assert "companies.org_id = " in sql and "company_aliases.org_id = " in sql
    assert await queries.find_companies_by_domains(conn, ORG, []) == {}


async def test_upsert_companies_fills_blanks_in_one_statement() -> None:
    conn = ManyConn(
        [[{"id": uuid4(), "domain": "a.com"}, {"id": uuid4(), "domain": "b.com"}]]
    )
    rows = [
        {"name": "A", "domain": "a.com", "sector": "Fintech"},
        {"name": "B", "domain": "b.com"},
    ]
    saved = await queries.upsert_companies(conn, ORG, rows)
    assert set(saved) == {"a.com", "b.com"}
    (sql,) = conn.sql
    assert "ON CONFLICT (org_id, domain) DO UPDATE" in sql
    assert "sector = coalesce(companies.sector, excluded.sector)" in sql
    assert "name = " not in sql.split("DO UPDATE", 1)[1]


async def test_bulk_link_keeps_existing_and_filters_reads_by_org() -> None:
    approver = uuid4()
    conn = ManyConn([])
    await queries.link_project_companies(
        conn, ORG, uuid4(), [uuid4(), uuid4()], "monitoring", approver
    )
    assert "ON CONFLICT (project_id, company_id) DO NOTHING" in conn.sql[0]
    assert "monitoring" in conn.params[0].values()
    assert approver in conn.params[0].values()
    await queries.list_linked_company_ids(conn, ORG, uuid4(), [uuid4()])
    assert "project_companies.org_id = " in conn.sql[1]
