from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.dialects import postgresql

from app import auth
from app.config import get_settings
from app.features.schedules import queries, routes
from app.features.schedules.rules import ORG_DEFAULTS
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

GOOD = {
    "discovery_frequency": "weekly",
    "refresh_frequency": "every_4_hours",
    "run_time": "06:30",
    "weekly_day": 2,
}


class FakeConn:
    """Records the compiled SQL of each query and returns no rows."""

    def __init__(self) -> None:
        self.sql: list[str] = []
        self.params: list[dict] = []

    async def execute(self, stmt: Any) -> "FakeConn":
        compiled = stmt.compile(dialect=postgresql.dialect())
        self.sql.append(" ".join(str(compiled).split()))
        self.params.append(compiled.params)
        return self

    def mappings(self) -> "FakeConn":
        return self

    def first(self) -> None:
        return None

    def __iter__(self):
        return iter([])


async def test_org_without_settings_gets_the_defaults() -> None:
    conn = FakeConn()
    org_id = uuid4()
    settings = await queries.get_org_settings(conn, org_id)
    assert settings == {**ORG_DEFAULTS, "updated_by": None, "updated_at": None}
    assert org_id in conn.params[0].values()


async def test_project_schedules_filter_by_org_only_when_given() -> None:
    everyone, one_org = FakeConn(), FakeConn()
    org_id = uuid4()
    await queries.list_project_schedules(everyone)
    await queries.list_project_schedules(one_org, org_id)
    assert "projects.org_id = %(org_id_1)s" not in everyone.sql[0]
    assert one_org.params[0]["org_id_1"] == org_id
    sql = one_org.sql[0]
    # Orgs with no saved settings still get rows, with the defaults filled in.
    assert "LEFT OUTER JOIN org_settings" in sql
    assert "coalesce(org_settings.run_time" in sql
    assert "EXISTS (SELECT * FROM project_companies" in sql


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> dict:
    s: dict = {"profiles": {}, "settings": {}, "audit": []}

    @asynccontextmanager
    async def open_conn():
        yield None

    async def get_profile(conn, uid):
        return s["profiles"].get(uid)

    async def get_org_settings(conn, org_id):
        saved = s["settings"].get(org_id)
        if saved is None:
            return {**ORG_DEFAULTS, "updated_by": None, "updated_at": None}
        return {**saved, "updated_at": None}

    async def upsert_org_settings(conn, org_id, user_id, values):
        s["settings"][org_id] = {**values, "updated_by": user_id}

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s["audit"].append({"entity": entity, "action": action, **kw})

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(auth, "open_conn", open_conn)
    monkeypatch.setattr(queries, "get_org_settings", get_org_settings)
    monkeypatch.setattr(queries, "upsert_org_settings", upsert_org_settings)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    return s


def add_user(store: dict, role: str) -> tuple[UUID, dict]:
    uid = uuid4()
    store["profiles"][uid] = {
        "id": uid,
        "org_id": uuid4(),
        "full_name": "Test User",
        "role": role,
        "org_name": "Demo Search Partners",
    }
    return uid, {"Authorization": f"Bearer {make_token(uid)}"}


async def test_anyone_reads_the_defaults(client: AsyncClient, store: dict) -> None:
    _, headers = add_user(store, "consultant")
    response = await client.get("/settings/schedule", headers=headers)
    assert response.status_code == 200
    assert response.json()["run_time"] == "07:00"
    assert response.json()["refresh_frequency"] == "daily"
    # Weekly since 26e: each discovery run costs Exa credits.
    assert response.json()["discovery_frequency"] == "weekly"
    assert response.json()["schedules_enabled"] is get_settings().schedules_enabled


async def test_admin_saves_and_it_is_audited(client: AsyncClient, store: dict) -> None:
    uid, headers = add_user(store, "admin")
    response = await client.put("/settings/schedule", json=GOOD, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["refresh_frequency"] == "every_4_hours"
    assert response.json()["updated_by"] == str(uid)
    assert store["audit"] == [
        {
            "entity": "org_settings",
            "action": "update",
            "before": ORG_DEFAULTS,
            "after": GOOD,
        }
    ]


async def test_consultant_cannot_change(client: AsyncClient, store: dict) -> None:
    _, headers = add_user(store, "consultant")
    response = await client.put("/settings/schedule", json=GOOD, headers=headers)
    assert response.status_code == 403
    assert store["audit"] == []


@pytest.mark.parametrize(
    "change",
    [
        {"discovery_frequency": "every_4_hours"},
        {"refresh_frequency": "hourly"},
        {"run_time": "7:00"},
        {"run_time": "25:00"},
        {"weekly_day": 7},
    ],
)
async def test_rejects_invalid_settings(
    client: AsyncClient, store: dict, change: dict
) -> None:
    _, headers = add_user(store, "admin")
    response = await client.put(
        "/settings/schedule", json=GOOD | change, headers=headers
    )
    assert response.status_code == 422


async def test_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/settings/schedule")).status_code == 401
