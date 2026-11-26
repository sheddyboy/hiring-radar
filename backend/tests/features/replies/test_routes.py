from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.config import get_settings
from app.features.opportunities import queries as opportunity_queries
from app.features.projects import queries as project_queries
from app.features.replies import queries, routes
from app.features.runs import queries as run_queries
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
MEMBER = uuid4()
OUTSIDER = uuid4()
PROJECT = uuid4()
OPP = uuid4()
REPLY = uuid4()
NOW = datetime(2026, 11, 25, tzinfo=UTC)


def headers(uid: UUID = MEMBER) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


class Store:
    def __init__(self) -> None:
        self.is_demo = True
        self.reply: dict | None = None
        self.runs: list[dict] = []
        self.run_free = True
        self.applied: list[tuple] = []
        self.events: list[str] = []
        self.audits: list[dict] = []


def row(**kw) -> dict:
    return {
        "id": REPLY,
        "opportunity_id": OPP,
        "body": "Out of office until Monday.",
        "received_on": date(2026, 11, 25),
        "class": None,
        "confidence": None,
        "reason": None,
        "next_step": None,
        "return_on": None,
        "referral_role": None,
        "source": None,
        "stage_before": None,
        "stopped_task_ids": [],
        "classified_at": None,
        "created_at": NOW,
    } | kw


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
            "contact_id": None,
            "stage": "contacted",
        }

    async def insert_reply(
        conn, org_id, opportunity_id, contact_id, body, received_on, uid
    ):
        s.reply = row(body=body, received_on=received_on)
        return REPLY

    async def get_reply(conn, org_id, reply_id):
        return dict(s.reply) if s.reply and reply_id == REPLY else None

    async def delete_reply(conn, org_id, reply_id):
        s.reply = None

    async def create_run(conn, org_id, project_id, user_id, kind, payload):
        if not s.run_free:
            return None
        s.runs.append({"kind": kind, "payload": payload})
        return {"id": uuid4()}

    async def apply_class(conn, org_id, reply, values, source, actor_id):
        s.applied.append((values["class"], source, values["next_step"]))
        s.reply |= values | {"source": source, "stage_before": "contacted"}

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        s.events.append(kind)

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        assert "Out of office" not in str(kw)
        s.audits.append({"action": action} | kw)

    for target, fn in [
        (auth, get_profile),
        (project_queries, get_project),
        (project_queries, list_members),
        (opportunity_queries, get_opportunity),
        (opportunity_queries, add_event),
        (queries, insert_reply),
        (queries, get_reply),
        (queries, delete_reply),
        (run_queries, create_run),
        (routes, apply_class),
        (routes, write_audit),
    ]:
        monkeypatch.setattr(target, fn.__name__, fn)
    return s


async def test_paste_saves_and_queues(client: AsyncClient, store: Store) -> None:
    res = await client.post(
        f"/opportunities/{OPP}/replies",
        json={"body": "  Out of office until Monday.  "},
        headers=headers(),
    )
    assert res.status_code == 201, res.text
    assert res.json()["reply_class"] is None and res.json()["received_on"] == str(
        date.today()
    )
    assert store.runs == [
        {"kind": "reply_classify", "payload": {"reply_id": str(REPLY)}}
    ]
    assert (
        store.events == ["reply_added"] and store.audits[0]["action"] == "paste_reply"
    )


async def test_paste_waits_when_a_reply_is_being_read(
    client: AsyncClient, store: Store
) -> None:
    store.run_free = False
    res = await client.post(
        f"/opportunities/{OPP}/replies", json={"body": "Hi"}, headers=headers()
    )
    assert res.status_code == 201 and store.runs == []
    again = await client.post(f"/replies/{REPLY}/classify", headers=headers())
    assert again.status_code == 409
    store.run_free = True
    again = await client.post(f"/replies/{REPLY}/classify", headers=headers())
    assert again.status_code == 202 and len(store.runs) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"body": ""},
        {"body": "x" * 5001},
        {"body": "Hi", "received_on": (date.today() + timedelta(days=1)).isoformat()},
        {"body": "Hi", "received_on": (date.today() - timedelta(days=61)).isoformat()},
    ],
)
async def test_paste_validation(client: AsyncClient, store: Store, body: dict) -> None:
    res = await client.post(
        f"/opportunities/{OPP}/replies", json=body, headers=headers()
    )
    assert res.status_code == 422


async def test_override_applies_the_consultants_class(
    client: AsyncClient, store: Store
) -> None:
    store.reply = row(**{"class": "interested", "confidence": "high", "reason": "r"})
    res = await client.put(
        f"/replies/{REPLY}/class",
        json={"reply_class": "out_of_office"},
        headers=headers(),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["reply_class"] == "out_of_office" and body["source"] == "consultant"
    assert body["paused_until"] == "2026-12-02"
    assert store.applied == [
        ("out_of_office", "consultant", routes.NEXT_STEPS["out_of_office"])
    ]
    assert store.events == ["reply_overridden"]


async def test_delete_and_rights(client: AsyncClient, store: Store) -> None:
    store.reply = row()
    res = await client.delete(f"/replies/{REPLY}", headers=headers(OUTSIDER))
    assert res.status_code in (403, 404) and store.reply is not None
    res = await client.delete(f"/replies/{REPLY}", headers=headers())
    assert res.status_code == 204 and store.reply is None
    assert store.events == ["reply_deleted"]


async def test_people_switch(client: AsyncClient, store: Store) -> None:
    store.is_demo = False
    res = await client.post(
        f"/opportunities/{OPP}/replies", json={"body": "Hi"}, headers=headers()
    )
    assert res.status_code == 404


async def test_examples_for_the_demo(client: AsyncClient, store: Store) -> None:
    res = await client.get("/replies/examples", headers=headers())
    assert res.status_code == 200 and len(res.json()) == 5
    assert {"key", "label", "company", "text"} == set(res.json()[0])
    store.is_demo = False
    assert (await client.get("/replies/examples", headers=headers())).status_code == 404


async def test_a_class_change_keeps_the_return_date(
    client: AsyncClient, store: Store
) -> None:
    store.reply = row(**{"class": "out_of_office", "return_on": date(2026, 11, 30)})
    await client.put(
        f"/replies/{REPLY}/class", json={"reply_class": "interested"}, headers=headers()
    )
    res = await client.put(
        f"/replies/{REPLY}/class",
        json={"reply_class": "out_of_office"},
        headers=headers(),
    )
    assert (
        res.json()["return_on"] == "2026-11-30"
        and res.json()["paused_until"] == "2026-12-01"
    )
