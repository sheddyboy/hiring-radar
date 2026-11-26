from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.config import get_settings
from app.features.contacts import queries as contact_queries
from app.features.opportunities import queries as opportunity_queries
from app.features.projects import queries as project_queries
from app.features.runs import queries as run_queries
from app.features.tasks import queries, routes, stops
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
MEMBER = uuid4()
OUTSIDER = uuid4()
PROJECT = uuid4()
OPP = uuid4()
TASK = uuid4()
CONTACT = uuid4()
NOW = datetime(2026, 11, 25, tzinfo=UTC)


def headers(uid: UUID = MEMBER) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


def task_row(**kw) -> dict:
    return {
        "id": TASK,
        "opportunity_id": OPP,
        "kind": "email",
        "step": 1,
        "due_on": date.today() - timedelta(days=1),
        "status": "open",
        "note": None,
        "stop_reason": None,
        "stop_detail": None,
        "stopped_at": None,
        "done_at": None,
        "created_at": NOW,
        "updated_at": NOW,
    } | kw


class Store:
    def __init__(self) -> None:
        self.is_demo = True
        self.task = task_row()
        self.others: list[dict] = []
        self.stop: tuple[str, str] | None = None
        self.applied: list[UUID] = []
        self.runs: list[dict] = []
        self.events: list[str] = []
        self.audits: list[dict] = []
        self.replied_at = None
        self.contact: dict | None = {
            "id": CONTACT,
            "job_title": "CEO",
            "full_name": "Tamsin Okonkwo-Reyes",
            "unsubscribed_at": None,
        }
        self.withdrawn: list[UUID] = []
        self.calls: list[tuple] = []


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    s = Store()
    monkeypatch.setattr(get_settings(), "people_features_enabled", True)
    # The demo org's runs are queued on the demo (replay) server only.
    monkeypatch.setattr(get_settings(), "demo_mode", "replay")

    async def get_profile(conn, uid):
        return {
            "id": uid,
            "org_id": ORG,
            "full_name": "Demo Consultant",
            "role": "consultant",
            "org_name": "Demo Search Partners",
            "org_is_demo": s.is_demo,
        }

    async def get_project(conn, org_id, project_id):
        return {"id": project_id} if (org_id, project_id) == (ORG, PROJECT) else None

    async def list_members(conn, org_id, project_id):
        return [{"profile_id": MEMBER, "role": "owner"}]

    async def get_opportunity(conn, org_id, opportunity_id):
        if opportunity_id != OPP:
            return None
        return {
            "id": OPP,
            "project_id": PROJECT,
            "company_id": uuid4(),
            "company_name": "Northwind Pay",
            "company_domain": "northwindpay.example",
            "vacancy_title": "Chief Financial Officer",
            "contact_id": CONTACT if s.contact else None,
            "replied_at": s.replied_at,
        }

    async def get_task(conn, org_id, task_id):
        return dict(s.task) if task_id == TASK else None

    async def opportunity_tasks(conn, org_id, opportunity_id):
        return [s.task, *s.others]

    async def update_task(conn, org_id, task_id, values):
        s.task |= values

    async def withdraw_email(conn, org_id, task_id):
        s.withdrawn.append(task_id)

    async def insert_call(conn, org_id, opportunity_id, due_on, note, user_id):
        s.calls.append((due_on, note))
        s.task = task_row(kind="call", step=None, due_on=due_on, note=note)
        return TASK

    async def list_tasks(conn, org_id, status):
        assert org_id == ORG
        row = s.task | {
            "project_id": PROJECT,
            "company_name": "Northwind Pay",
            "vacancy_title": "Chief Financial Officer",
            "signal_summary": None,
            "contact_title": "CEO",
            "message_id": None,
            "message_status": None,
        }
        return [row] if row["status"] == status else []

    async def check(conn, org_id, o):
        return s.stop

    async def apply_stops(conn, org_id, o, actor_id=None):
        s.applied.append(o["id"])
        if s.stop or o.get("replied_at"):
            s.task |= {"status": "stopped", "stop_reason": "replied"}
        return s.stop

    @asynccontextmanager
    async def open_conn():
        yield None

    async def create_run(conn, org_id, project_id, user_id, kind, payload):
        run = {
            "id": uuid4(),
            "org_id": org_id,
            "project_id": project_id,
            "created_by": user_id,
            "kind": kind,
            "status": "queued",
            "payload": payload,
            "stats": {},
            "error": None,
            "created_at": NOW,
            "started_at": None,
            "finished_at": None,
        }
        s.runs.append(run)
        return run

    async def update_opportunity(conn, org_id, opportunity_id, values):
        s.replied_at = values["replied_at"]

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        s.events.append(kind)

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        assert "Tamsin" not in str(kw)
        s.audits.append({"action": action} | kw)

    async def get_contact(conn, org_id, cid):
        return dict(s.contact) if s.contact and cid == CONTACT else None

    async def mark_unsubscribed(conn, org_id, cid):
        s.contact["unsubscribed_at"] = NOW

    async def opportunities_with_contact(conn, org_id, cid):
        return [{"id": OPP, "project_id": PROJECT}]

    for target, fn in [
        (auth, get_profile),
        (project_queries, get_project),
        (project_queries, list_members),
        (opportunity_queries, get_opportunity),
        (opportunity_queries, update_opportunity),
        (opportunity_queries, add_event),
        (queries, get_task),
        (queries, opportunity_tasks),
        (queries, update_task),
        (queries, withdraw_email),
        (queries, insert_call),
        (queries, list_tasks),
        (stops, check),
        (stops, apply_stops),
        (routes, open_conn),
        (routes, write_audit),
        (run_queries, create_run),
        (contact_queries, get_contact),
        (contact_queries, mark_unsubscribed),
        (contact_queries, opportunities_with_contact),
    ]:
        monkeypatch.setattr(target, fn.__name__, fn)
    return s


async def test_lists_tasks_for_org_members(client: AsyncClient, store: Store) -> None:
    res = await client.get("/tasks", headers=headers())
    assert res.status_code == 200
    [row] = res.json()
    assert row["company_name"] == "Northwind Pay" and row["step"] == 1
    assert (await client.get("/tasks?status=stopped", headers=headers())).json() == []


async def test_people_switch_hides_tasks(client: AsyncClient, store: Store) -> None:
    store.is_demo = False
    assert (await client.get("/tasks", headers=headers())).status_code == 404
    res = await client.post(f"/tasks/{TASK}/draft", headers=headers())
    assert res.status_code == 404


async def test_draft_a_due_follow_up(client: AsyncClient, store: Store) -> None:
    res = await client.post(f"/tasks/{TASK}/draft", headers=headers())
    assert res.status_code == 201, res.text
    [run] = store.runs
    assert run["kind"] == "follow_up_draft" and run["payload"] == {"task_id": str(TASK)}


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"due_on": date.today() + timedelta(days=3)}, "due on"),
        ({"status": "done"}, "already done"),
        ({"status": "stopped", "stop_detail": "They replied"}, "stopped: They replied"),
        ({"kind": "call", "step": None}, "Only an email"),
    ],
)
async def test_draft_refusals(
    client: AsyncClient, store: Store, change: dict, detail: str
) -> None:
    store.task |= change
    res = await client.post(f"/tasks/{TASK}/draft", headers=headers())
    assert res.status_code == 409 and detail in res.json()["detail"]
    assert store.runs == []


async def test_step_two_waits_for_step_one(client: AsyncClient, store: Store) -> None:
    store.task |= {"step": 2}
    store.others = [task_row(id=uuid4(), step=1)]
    res = await client.post(f"/tasks/{TASK}/draft", headers=headers())
    assert res.status_code == 409 and "earlier follow-up" in res.json()["detail"]
    store.others[0]["status"] = "skipped"
    res = await client.post(f"/tasks/{TASK}/draft", headers=headers())
    assert res.status_code == 201


async def test_stop_rules_refuse_and_record(client: AsyncClient, store: Store) -> None:
    store.stop = ("client", "Northwind Pay is now a client")
    res = await client.post(f"/tasks/{TASK}/draft", headers=headers())
    assert res.status_code == 409 and "now a client" in res.json()["detail"]
    # Recorded in its own transaction, so the refusal does not roll it back.
    assert store.applied == [OPP] and store.runs == []


async def test_edit_rights_needed(client: AsyncClient, store: Store) -> None:
    res = await client.post(f"/tasks/{TASK}/skip", headers=headers(OUTSIDER))
    assert res.status_code in (403, 404)


async def test_skip_withdraws_its_email(client: AsyncClient, store: Store) -> None:
    res = await client.post(f"/tasks/{TASK}/skip", headers=headers())
    assert res.status_code == 200 and res.json()["status"] == "skipped"
    assert store.withdrawn == [TASK] and store.events == ["task_skipped"]
    again = await client.post(f"/tasks/{TASK}/skip", headers=headers())
    assert again.status_code == 409


async def test_call_tasks(client: AsyncClient, store: Store) -> None:
    due = (date.today() + timedelta(days=2)).isoformat()
    res = await client.post(
        f"/opportunities/{OPP}/tasks",
        json={"due_on": due, "note": "  Ask  about the board  "},
        headers=headers(),
    )
    assert res.status_code == 201 and res.json()["kind"] == "call"
    assert store.calls[0][1] == "Ask about the board"
    done = await client.post(f"/tasks/{TASK}/done", headers=headers())
    assert done.status_code == 200 and done.json()["status"] == "done"
    store.task = task_row()
    email = await client.post(f"/tasks/{TASK}/done", headers=headers())
    assert email.status_code == 409


async def test_mark_replied_stops_follow_ups(client: AsyncClient, store: Store) -> None:
    res = await client.post(f"/opportunities/{OPP}/replied", headers=headers())
    assert res.status_code == 200
    assert store.replied_at is not None and store.applied == [OPP]
    assert res.json()[0]["status"] == "stopped"
    assert (
        store.events == ["reply_marked"] and store.audits[0]["action"] == "mark_replied"
    )
    # Marking again changes nothing but still applies the rules.
    await client.post(f"/opportunities/{OPP}/replied", headers=headers())
    assert store.events == ["reply_marked"]


async def test_mark_unsubscribed(client: AsyncClient, store: Store) -> None:
    res = await client.post(f"/opportunities/{OPP}/unsubscribed", headers=headers())
    assert res.status_code == 200
    assert store.contact["unsubscribed_at"] == NOW and store.applied == [OPP]
    assert store.events == ["unsubscribed"]
    store.contact = None
    res = await client.post(f"/opportunities/{OPP}/unsubscribed", headers=headers())
    assert res.status_code == 409
