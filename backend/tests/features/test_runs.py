from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.config import get_settings
from app.features.projects import queries as project_queries
from app.features.runs import queries, routes
from app.streaming import format_sse
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
OTHER_ORG = uuid4()


class Store:
    """In-memory stand-in for run, project and profile queries."""

    def __init__(self) -> None:
        self.profiles: dict[UUID, dict] = {}
        self.projects: dict[UUID, dict] = {}
        self.members: dict[UUID, list[dict]] = {}
        self.runs: dict[UUID, dict] = {}
        self.events: list[dict] = []
        self.audit: list[dict] = []
        # Called after each event poll, so tests can move a run along mid-stream.
        self.on_poll = lambda: None


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    s = Store()

    @asynccontextmanager
    async def open_conn():
        yield None

    async def get_profile(conn, uid):
        return s.profiles.get(uid)

    async def get_project(conn, org_id, project_id):
        project = s.projects.get(project_id)
        return project if project and project["org_id"] == org_id else None

    async def list_members(conn, org_id, project_id):
        return s.members.get(project_id, [])

    async def create_run(conn, org_id, project_id, created_by, kind, payload):
        # Mirrors the partial unique index on active (project_id, kind).
        for r in s.runs.values():
            active = r["status"] in ("queued", "running")
            if active and (r["project_id"], r["kind"]) == (project_id, kind):
                return None
        row = {
            "id": uuid4(),
            "org_id": org_id,
            "project_id": project_id,
            "created_by": created_by,
            "kind": kind,
            "status": "queued",
            "payload": payload,
            "stats": {},
            "error": None,
            "created_at": datetime.now(UTC),
            "started_at": None,
            "finished_at": None,
        }
        s.runs[row["id"]] = row
        return dict(row)

    async def get_run(conn, org_id, run_id):
        run = s.runs.get(run_id)
        return dict(run) if run and run["org_id"] == org_id else None

    async def list_runs(conn, org_id, project_id):
        return [
            dict(r)
            for r in s.runs.values()
            if r["org_id"] == org_id and r["project_id"] == project_id
        ]

    async def list_events_after(conn, org_id, run_id, after_id):
        rows = [
            e
            for e in s.events
            if e["org_id"] == org_id and e["run_id"] == run_id and e["id"] > after_id
        ]
        s.on_poll()
        return rows

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audit.append({"entity": entity, "action": action, **kw})

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(auth, "open_conn", open_conn)
    monkeypatch.setattr(routes, "open_conn", open_conn)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    for fn in (create_run, get_run, list_runs, list_events_after):
        monkeypatch.setattr(queries, fn.__name__, fn)
    monkeypatch.setattr(get_settings(), "sse_poll_seconds", 0.0)
    return s


def add_user(store: Store, role: str = "consultant", org_id: UUID = ORG) -> UUID:
    uid = uuid4()
    store.profiles[uid] = {
        "id": uid,
        "org_id": org_id,
        "full_name": "Test User",
        "role": role,
        "org_name": "Demo Search Partners",
    }
    return uid


def headers(uid: UUID) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


def add_project(store: Store, owner: UUID, org_id: UUID = ORG) -> UUID:
    pid = uuid4()
    store.projects[pid] = {"id": pid, "org_id": org_id, "name": "Fintech CFOs"}
    store.members[pid] = [{"profile_id": owner, "role": "owner"}]
    return pid


def add_event(store: Store, run_id: UUID, kind: str, message: str) -> None:
    store.events.append(
        {
            "id": len(store.events) + 1,
            "org_id": store.runs[run_id]["org_id"],
            "run_id": run_id,
            "kind": kind,
            "message": message,
            "data": {},
            "created_at": datetime.now(UTC),
        }
    )


async def start(client: AsyncClient, uid: UUID, project_id: UUID) -> dict:
    body = {"project_id": str(project_id), "kind": "demo"}
    response = await client.post("/runs", json=body, headers=headers(uid))
    assert response.status_code == 201, response.text
    return response.json()


async def test_member_creates_run_and_audits(client: AsyncClient, store: Store) -> None:
    uid = add_user(store)
    pid = add_project(store, uid)
    run = await start(client, uid, pid)
    assert (run["status"], run["kind"], run["created_by"]) == (
        "queued",
        "demo",
        str(uid),
    )
    assert store.audit == [
        {
            "entity": "run",
            "action": "create",
            "after": {"project_id": pid, "kind": "demo"},
        }
    ]


async def test_non_member_cannot_create(client: AsyncClient, store: Store) -> None:
    pid = add_project(store, add_user(store))
    body = {"project_id": str(pid), "kind": "demo"}
    response = await client.post("/runs", json=body, headers=headers(add_user(store)))
    assert response.status_code == 403
    assert store.runs == {}


async def test_unknown_kind_rejected(client: AsyncClient, store: Store) -> None:
    uid = add_user(store)
    body = {"project_id": str(add_project(store, uid)), "kind": "mine_bitcoin"}
    response = await client.post("/runs", json=body, headers=headers(uid))
    assert response.status_code == 422
    assert store.runs == {}


async def test_demo_mode_refuses_runs_it_cannot_replay(
    client: AsyncClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "demo_mode", "replay")
    uid = add_user(store)
    store.profiles[uid]["org_is_demo"] = True
    pid = str(add_project(store, uid))
    body = {"project_id": pid, "kind": "llm_demo"}
    response = await client.post("/runs", json=body, headers=headers(uid))
    assert response.status_code == 409
    assert "Not available in the demo" in response.json()["detail"]
    assert store.runs == {}
    # Since slice 27c discovery replays too.
    body = {"project_id": pid, "kind": "discovery"}
    response = await client.post("/runs", json=body, headers=headers(uid))
    assert response.status_code == 201


@pytest.mark.parametrize(
    ("mode", "demo_org", "says"),
    [("off", True, "demo server"), ("replay", False, "only runs the demo")],
)
async def test_a_run_no_worker_here_would_take_is_refused(
    client: AsyncClient,
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    demo_org: bool,
    says: str,
) -> None:
    # Workers claim only their own mode's orgs, so such a run would wait
    # forever (25 Nov review, finding 9).
    monkeypatch.setattr(get_settings(), "demo_mode", mode)
    uid = add_user(store)
    store.profiles[uid]["org_is_demo"] = demo_org
    body = {"project_id": str(add_project(store, uid)), "kind": "discovery"}
    response = await client.post("/runs", json=body, headers=headers(uid))
    assert response.status_code == 409
    assert says in response.json()["detail"]
    assert store.runs == {}


async def test_duplicate_active_run_conflicts(
    client: AsyncClient, store: Store
) -> None:
    uid = add_user(store)
    pid = add_project(store, uid)
    first = await start(client, uid, pid)
    body = {"project_id": str(pid), "kind": "demo"}
    response = await client.post("/runs", json=body, headers=headers(uid))
    assert response.status_code == 409
    store.runs[UUID(first["id"])]["status"] = "done"
    await start(client, uid, pid)
    assert len(store.audit) == 2


async def test_other_org_cannot_see_run(client: AsyncClient, store: Store) -> None:
    uid = add_user(store)
    run = await start(client, uid, add_project(store, uid))
    outsider = headers(add_user(store, role="admin", org_id=OTHER_ORG))
    assert (await client.get(f"/runs/{run['id']}", headers=outsider)).status_code == 404
    events = await client.get(f"/runs/{run['id']}/events", headers=outsider)
    assert events.status_code == 404


async def test_list_by_project(client: AsyncClient, store: Store) -> None:
    uid = add_user(store)
    pid = add_project(store, uid)
    other = add_project(store, uid)
    await start(client, uid, pid)
    await start(client, uid, other)
    response = await client.get(f"/runs?project_id={pid}", headers=headers(uid))
    assert [r["project_id"] for r in response.json()] == [str(pid)]


async def test_requires_auth(client: AsyncClient, store: Store) -> None:
    assert (await client.get(f"/runs/{uuid4()}")).status_code == 401
    assert (await client.get(f"/runs/{uuid4()}/events")).status_code == 401


def parse_sse(text: str) -> list[dict]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(
            line.split(": ", 1) for line in block.splitlines() if line[0] != ":"
        )
        if fields:
            events.append(fields)
    return events


async def test_stream_follows_run_to_done(client: AsyncClient, store: Store) -> None:
    uid = add_user(store)
    run_id = UUID((await start(client, uid, add_project(store, uid)))["id"])
    store.runs[run_id]["status"] = "running"
    add_event(store, run_id, "started", "Started demo run")
    steps = iter([("progress", "Step 1 of 1"), ("done", "Run finished")])

    def worker_step() -> None:
        # Each poll the fake worker writes one more event, then finishes the run.
        step = next(steps, None)
        if step is None:
            store.runs[run_id]["status"] = "done"
        else:
            add_event(store, run_id, *step)

    store.on_poll = worker_step
    response = await client.get(f"/runs/{run_id}/events", headers=headers(uid))
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    assert [(e["id"], e["event"]) for e in events] == [
        ("1", "started"),
        ("2", "progress"),
        ("3", "done"),
    ]


async def test_stream_resumes_after_last_event_id(
    client: AsyncClient, store: Store
) -> None:
    uid = add_user(store)
    run_id = UUID((await start(client, uid, add_project(store, uid)))["id"])
    for kind in ("started", "progress", "done"):
        add_event(store, run_id, kind, kind)
    store.runs[run_id]["status"] = "done"
    response = await client.get(
        f"/runs/{run_id}/events", headers={**headers(uid), "Last-Event-ID": "2"}
    )
    assert [e["id"] for e in parse_sse(response.text)] == ["3"]


def test_format_sse() -> None:
    event = {
        "id": 7,
        "kind": "progress",
        "message": "Step 1 of 3",
        "data": {"step": 1},
        "created_at": datetime(2026, 11, 5, tzinfo=UTC),
    }
    assert format_sse(event) == (
        "id: 7\nevent: progress\n"
        'data: {"message": "Step 1 of 3", "data": {"step": 1}, '
        '"created_at": "2026-11-05T00:00:00+00:00"}\n\n'
    )


# Cancelling a queued run.


@pytest.fixture
def cancels(store: Store, monkeypatch: pytest.MonkeyPatch) -> Store:
    async def cancel_run(conn, org_id, run_id):
        run = store.runs.get(run_id)
        if not run or run["org_id"] != org_id or run["status"] != "queued":
            return None
        run["status"] = "cancelled"
        return dict(run)

    async def emit_event(conn, org_id, run_id, kind, message, data=None):
        add_event(store, run_id, kind, message)

    monkeypatch.setattr(queries, "cancel_run", cancel_run)
    monkeypatch.setattr(routes, "emit_event", emit_event)
    return store


async def cancel(client: AsyncClient, uid: UUID, run_id: str) -> object:
    return await client.post(f"/runs/{run_id}/cancel", headers=headers(uid))


async def test_member_cancels_a_queued_run(client: AsyncClient, cancels: Store) -> None:
    uid = add_user(cancels)
    run = await start(client, uid, add_project(cancels, uid))
    response = await cancel(client, uid, run["id"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"
    assert [(e["kind"], e["message"]) for e in cancels.events] == [
        ("cancelled", "Cancelled by Test User")
    ]
    assert cancels.audit[-1] == {
        "entity": "run",
        "action": "cancel",
        "after": {"kind": "demo"},
    }


async def test_only_queued_runs_cancel(client: AsyncClient, cancels: Store) -> None:
    uid = add_user(cancels)
    run = await start(client, uid, add_project(cancels, uid))
    cancels.runs[UUID(run["id"])]["status"] = "running"
    response = await cancel(client, uid, run["id"])
    assert response.status_code == 409
    assert cancels.events == []


async def test_cancel_needs_edit_rights_and_the_same_org(
    client: AsyncClient, cancels: Store
) -> None:
    uid = add_user(cancels)
    run = await start(client, uid, add_project(cancels, uid))
    assert (await cancel(client, add_user(cancels), run["id"])).status_code == 403
    other = add_user(cancels, org_id=OTHER_ORG)
    assert (await cancel(client, other, run["id"])).status_code == 404
    assert (await client.post(f"/runs/{run['id']}/cancel")).status_code == 401
    assert cancels.runs[UUID(run["id"])]["status"] == "queued"
