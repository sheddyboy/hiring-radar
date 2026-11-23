from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.features.companies.enrichment import queries

ORG = uuid4()


class FakeConn:
    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, stmt: Any) -> Any:
        self.sql.append(str(stmt.compile(dialect=postgresql.dialect())))
        return self

    def mappings(self) -> list:
        return []


async def test_default_selection_filters_org_status_and_retry() -> None:
    conn = FakeConn()
    await queries.list_companies_to_enrich(
        conn, ORG, uuid4(), None, datetime.now(UTC), 100
    )
    [sql] = conn.sql
    assert "project_companies.org_id = " in sql and "companies.org_id = " in sql
    assert "NOT IN" in sql
    assert "companies.enriched_at IS NULL OR companies.enriched_at <" in sql
    assert "companies.linkedin_url IS NULL" in sql
    assert "LIMIT" in sql


async def test_named_selection_skips_the_retry_window() -> None:
    conn = FakeConn()
    await queries.list_companies_to_enrich(
        conn, ORG, uuid4(), [uuid4()], datetime.now(UTC), 100
    )
    [sql] = conn.sql
    assert "companies.id IN" in sql
    assert "enriched_at" not in sql.split("WHERE", 1)[1]


async def test_fill_only_coalesces_and_keeps_existing_sources() -> None:
    conn = FakeConn()
    await queries.fill_company_fields(
        conn,
        ORG,
        uuid4(),
        {"size_band": "Small", "funding_date": date(2026, 10, 1)},
        {"size_band": "https://x"},
        True,
    )
    [sql] = conn.sql
    assert "size_band=coalesce(companies.size_band" in sql
    assert "funding_date=coalesce(companies.funding_date" in sql
    # New sources first, so existing keys win in jsonb ||.
    assert "|| companies.field_sources" in sql
    assert "enriched_at=now()" in sql
    assert "companies.org_id = " in sql


async def test_fill_with_nothing_found_only_stamps() -> None:
    conn = FakeConn()
    await queries.fill_company_fields(conn, ORG, uuid4(), {}, {}, True)
    [sql] = conn.sql
    assert "enriched_at=now()" in sql and "updated_at" not in sql


async def test_fill_with_nothing_and_no_stamp_skips() -> None:
    conn = FakeConn()
    await queries.fill_company_fields(conn, ORG, uuid4(), {}, {}, False)
    assert conn.sql == []


async def test_fill_replaces_the_verified_number_outright() -> None:
    conn = FakeConn()
    await queries.fill_company_fields(
        conn, ORG, uuid4(), {}, {}, False, {"companies_house_number": "12345678"}
    )
    [sql] = conn.sql
    assert "companies_house_number=%(companies_house_number)s" in sql
    assert "coalesce" not in sql
