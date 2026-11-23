from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.dialects import postgresql

from app import auth, cron
from app.config import get_settings
from app.features.activity import queries, routes
from app.features.runs import queries as run_queries
from app.features.schedules import queries as schedule_queries
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

NOW = datetime(2026, 11, 9, 12, tzinfo=UTC)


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

    def __iter__(self):
        return iter([])

    def scalar_one_or_none(self) -> None:
        return None

    def scalars(self) -> list:
        return []

    def first(self) -> None:
        return None


def test_worker_online_within_three_beats_offline_after() -> None:
    assert routes.worker_status(NOW - timedelta(seconds=40), NOW).online
    assert not routes.worker_status(NOW - timedelta(seconds=50), NOW).online
    assert not routes.worker_status(None, NOW).online


# Every query is scoped to the caller's org.


@pytest.mark.parametrize(
    "query",
    [
        queries.list_active_runs,
        queries.list_recent_failures,
        queries.last_system_run_at,
    ],
)
async def test_queries_filter_by_org(query) -> None:
    conn = FakeConn()
    org_id = uuid4()
    await query(conn, org_id)
    assert org_id in conn.params[0].values()


# The endpoint.


@pytest.fixture
def user(monkeypatch: pytest.MonkeyPatch) -> dict:
    org_id = uuid4()
    uid = uuid4()
    profile = {
        "id": uid,
        "org_id": org_id,
        "full_name": "Test User",
        "role": "consultant",
        "org_name": "Demo Search Partners",
    }

    @asynccontextmanager
    async def open_conn():
        yield None

    async def get_profile(conn, user_id):
        return profile if user_id == uid else None

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(auth, "open_conn", open_conn)
    return profile


def run_row(org_id: UUID, status: str) -> dict:
    return {
        "id": uuid4(),
        "org_id": org_id,
        "project_id": uuid4(),
        "project_name": "UK AI Sales",
        "created_by": None,
        "kind": "refresh",
        "status": status,
        "payload": {},
        "stats": {},
        "error": "Timed out" if status == "failed" else None,
        "created_at": NOW,
        "started_at": None,
        "finished_at": None,
    }


async def test_activity_returns_the_callers_org_only(
    client: AsyncClient, user: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[UUID] = []
    org_id = user["org_id"]

    async def list_active_runs(conn, org):
        seen.append(org)
        return [run_row(org, "queued")]

    async def list_recent_failures(conn, org):
        seen.append(org)
        return [run_row(org, "failed")]

    async def last_system_run_at(conn, org):
        seen.append(org)
        return NOW

    async def list_project_schedules(conn, org):
        seen.append(org)
        return [
            {
                "id": uuid4(),
                "name": "UK AI Sales",
                "search_frequency": "weekly",
                "refresh_frequency": "default",
                "run_time": "default",
                "org_discovery_frequency": "daily",
                "org_refresh_frequency": "every_4_hours",
                "org_run_time": "07:00",
                "org_weekly_day": 0,
                "monitors_companies": True,
                "last_discovery_at": None,
                "last_refresh_at": None,
                "last_signals_at": None,
            }
        ]

    async def latest_worker_beat(conn):
        return None

    monkeypatch.setattr(get_settings(), "schedules_enabled", False)
    for fn in (list_active_runs, list_recent_failures, last_system_run_at):
        monkeypatch.setattr(queries, fn.__name__, fn)

    async def list_company_schedules(conn, org):
        seen.append(org)
        return [
            {
                "id": uuid4(),
                "name": "Sokin",
                "refresh_frequency": "every_2_hours",
                "last_refreshed_at": None,
                "last_company_run_at": None,
                "org_run_time": "07:00",
                "org_weekly_day": 0,
                "host_project_id": uuid4(),
            }
        ]

    monkeypatch.setattr(
        schedule_queries, "list_project_schedules", list_project_schedules
    )
    monkeypatch.setattr(
        schedule_queries, "list_company_schedules", list_company_schedules
    )
    monkeypatch.setattr(run_queries, "latest_worker_beat", latest_worker_beat)

    token = make_token(user["id"])
    response = await client.get(
        "/activity", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert seen == [org_id] * 5
    assert body["worker"] == {"online": False, "last_seen_at": None}
    assert body["schedule_check_seconds"] == 300
    assert body["schedules_enabled"] is False
    assert body["active"][0]["status"] == "queued"
    assert body["recent_failures"][0]["error"] == "Timed out"
    discovery, refresh = (body["schedule"][0][k] for k in ("discovery", "refresh"))
    assert (discovery["frequency"], discovery["frequency_inherited"]) == (
        "weekly",
        False,
    )
    assert (refresh["frequency"], refresh["state"]) == ("every_4_hours", "due")
    assert refresh["run_time"] == "07:00" and refresh["run_time_inherited"]
    (sokin,) = body["company_schedule"]
    assert (sokin["company_name"], sokin["frequency"], sokin["state"]) == (
        "Sokin",
        "every_2_hours",
        "due",
    )


async def test_activity_requires_auth(client: AsyncClient) -> None:
    response = await client.get("/activity")
    assert response.status_code == 401


async def test_schedule_check_queues_for_the_callers_org_and_audits(
    client: AsyncClient, user: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[UUID] = []
    audits: list[dict] = []
    counts = {
        "discovery": {"queued": 1, "skipped": 0},
        "refresh": {"queued": 2, "skipped": 1},
        "signals": {"queued": 1, "skipped": 0},
        "company_refresh": {"queued": 1, "skipped": 0},
    }

    async def queue_due(conn, org_id=None):
        seen.append(org_id)
        return counts

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        audits.append({"org": org_id, "actor": actor_id, "entity": entity, **kw})

    monkeypatch.setattr(cron, "queue_due", queue_due)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    # The button is a deliberate check, so it queues even with schedules off.
    monkeypatch.setattr(get_settings(), "schedules_enabled", False)
    token = make_token(user["id"])
    response = await client.post(
        "/activity/schedule-check", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200, response.text
    assert response.json() == counts
    assert seen == [user["org_id"]]
    assert audits == [
        {
            "org": user["org_id"],
            "actor": user["id"],
            "entity": "schedule",
            "after": counts,
        }
    ]


async def test_schedule_check_requires_auth(client: AsyncClient) -> None:
    response = await client.post("/activity/schedule-check")
    assert response.status_code == 401


async def test_cancel_queued_is_admin_only_and_audited(
    client: AsyncClient, user: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[UUID] = []
    audits: list[dict] = []
    ids = [uuid4(), uuid4()]

    async def cancel_queued_runs(conn, org_id):
        seen.append(org_id)
        return ids

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        audits.append({"entity": entity, "action": action, **kw})

    monkeypatch.setattr(run_queries, "cancel_queued_runs", cancel_queued_runs)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    headers = {"Authorization": f"Bearer {make_token(user['id'])}"}

    response = await client.post("/activity/cancel-queued", headers=headers)
    assert response.status_code == 403
    assert seen == []

    user["role"] = "admin"
    response = await client.post("/activity/cancel-queued", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"cancelled": 2}
    assert seen == [user["org_id"]]
    assert audits == [
        {
            "entity": "schedule",
            "action": "cancel_queued",
            "after": {"run_ids": [str(i) for i in ids]},
        }
    ]


async def test_cancel_queries_only_touch_the_orgs_queued_runs() -> None:
    conn = FakeConn()
    org_id = uuid4()
    await run_queries.cancel_run(conn, org_id, uuid4())
    await run_queries.cancel_queued_runs(conn, org_id)
    for sql, params in zip(conn.sql, conn.params, strict=True):
        assert "runs.org_id = " in sql and "runs.status = " in sql
        assert org_id in params.values() and "queued" in params.values()
