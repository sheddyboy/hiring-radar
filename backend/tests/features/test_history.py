from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.companies import queries as company_queries
from app.features.history import queries
from app.features.projects import queries as project_queries
from app.features.vacancies import queries as vacancy_queries
from tests.features.vacancies.test_queries import FakeConn
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
USER = uuid4()
PROJECT = uuid4()
COMPANY = uuid4()
VACANCY = uuid4()
HEADERS = {"Authorization": f"Bearer {make_token(USER)}"}


async def test_audit_query_filters_by_org_and_mention() -> None:
    conn = FakeConn()
    await queries.list_audit(conn, ORG, "project_id", PROJECT, 50)
    sql, params = conn.sql[0], conn.params[0]
    assert "audit_log.org_id = " in sql
    assert "profiles.org_id = " in sql
    assert "LEFT OUTER JOIN profiles" in sql
    assert "audit_log.after ->> " in sql and "audit_log.before ->> " in sql
    assert "ORDER BY audit_log.created_at DESC" in sql
    assert str(PROJECT) in params.values()
    assert "project_id" in params.values()
    assert 50 in params.values()


async def test_event_query_filters_by_org_and_vacancy() -> None:
    conn = FakeConn()
    await queries.list_vacancy_events(conn, ORG, VACANCY)
    sql = conn.sql[0]
    assert "vacancy_events.org_id = " in sql
    assert "vacancy_events.vacancy_id = " in sql
    assert "profiles.org_id = " in sql


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []
    now = datetime.now(UTC)

    async def get_profile(conn, uid: UUID) -> dict:
        return {
            "id": uid,
            "org_id": ORG,
            "full_name": "Jane Doe",
            "role": "consultant",
            "org_name": "Demo Search Partners",
        }

    async def get_project(conn, org_id, project_id):
        return {"id": project_id} if (org_id, project_id) == (ORG, PROJECT) else None

    async def list_members(conn, org_id, project_id) -> list:
        return []

    async def get_company(conn, org_id, company_id):
        return {"id": company_id} if company_id == COMPANY else None

    async def get_vacancy(conn, org_id, vacancy_id):
        return {"id": vacancy_id} if vacancy_id == VACANCY else None

    async def list_audit(conn, org_id, key, value, limit) -> list:
        calls.append((org_id, key, value, limit))
        return [
            {
                "id": uuid4(),
                "entity": "project_company",
                "entity_id": COMPANY,
                "action": "update_status",
                "actor_id": USER,
                "actor_name": "Jane Doe",
                "before": {"status": "new"},
                "after": {"status": "monitoring"},
                "created_at": now,
            }
        ]

    async def list_vacancy_events(conn, org_id, vacancy_id) -> list:
        calls.append((org_id, vacancy_id))
        return [
            {
                "id": 1,
                "kind": "first_seen",
                "data": {},
                "actor_id": None,
                "actor_name": None,
                "created_at": now,
            }
        ]

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    monkeypatch.setattr(company_queries, "get_company", get_company)
    monkeypatch.setattr(vacancy_queries, "get_vacancy", get_vacancy)
    monkeypatch.setattr(queries, "list_audit", list_audit)
    monkeypatch.setattr(queries, "list_vacancy_events", list_vacancy_events)
    return calls


async def test_project_history(client: AsyncClient, seen: list) -> None:
    res = await client.get(f"/projects/{PROJECT}/history", headers=HEADERS)
    assert res.status_code == 200
    assert res.json()[0]["actor_name"] == "Jane Doe"
    assert seen == [(ORG, "project_id", PROJECT, 100)]


async def test_company_history_with_limit(client: AsyncClient, seen: list) -> None:
    res = await client.get(f"/companies/{COMPANY}/history?limit=5", headers=HEADERS)
    assert res.status_code == 200
    assert seen == [(ORG, "company_id", COMPANY, 5)]


async def test_vacancy_events(client: AsyncClient, seen: list) -> None:
    res = await client.get(f"/vacancies/{VACANCY}/events", headers=HEADERS)
    assert res.status_code == 200
    assert res.json()[0]["actor_name"] is None
    assert seen == [(ORG, VACANCY)]


@pytest.mark.parametrize(
    "path",
    [
        f"/projects/{uuid4()}/history",
        f"/companies/{uuid4()}/history",
        f"/vacancies/{uuid4()}/events",
    ],
)
async def test_outside_org_is_404(client: AsyncClient, seen: list, path: str) -> None:
    res = await client.get(path, headers=HEADERS)
    assert res.status_code == 404
    assert seen == []


async def test_limit_capped(client: AsyncClient, seen: list) -> None:
    res = await client.get(f"/projects/{PROJECT}/history?limit=501", headers=HEADERS)
    assert res.status_code == 422
