from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.config import get_settings
from app.features.candidates import queries as candidate_queries
from app.features.opportunities import queries as opportunity_queries
from app.features.outreach import queries, routes
from app.features.projects import queries as project_queries
from app.features.runs import queries as run_queries
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
MEMBER = uuid4()
OUTSIDER = uuid4()
PROJECT = uuid4()
OPP = uuid4()
DRAFT = uuid4()
NOW = datetime(2026, 11, 24, tzinfo=UTC)
FACTS = [
    {
        "id": "F1",
        "kind": "achievement",
        "text": "Candidate achievement: Took ARR to £30m",
    }
]


def headers(uid: UUID = MEMBER) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


class Store:
    def __init__(self) -> None:
        self.is_demo = True
        self.blocked: str | None = None
        self.pick: dict | None = {"candidate_id": uuid4()}
        self.runs: list[tuple] = []
        self.draft = {
            "id": DRAFT,
            "opportunity_id": OPP,
            "kind": "first_touch",
            "status": "draft",
            "subject": "A COO for Brightvault",
            "body": "They took ARR to £30m.",
            "facts": FACTS,
            "flags": [],
            "contact_id": None,
            "candidate_id": None,
            "edited_at": None,
            "created_at": NOW,
            "updated_at": NOW,
        }
        self.events: list[tuple] = []
        self.audits: list[tuple] = []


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
        if (org_id, opportunity_id) != (ORG, OPP):
            return None
        return {
            "id": OPP,
            "project_id": PROJECT,
            "company_id": uuid4(),
            "company_name": "Brightvault",
            "company_domain": "brightvault.example",
            "vacancy_title": "Chief Operating Officer",
        }

    async def blocked_reason(conn, org_id, domain, name):
        return s.blocked

    async def get_pick(conn, org_id, opportunity_id):
        return s.pick

    async def create_run(conn, org_id, project_id, created_by, kind, payload):
        s.runs.append((kind, payload))
        return {
            "id": uuid4(),
            "org_id": org_id,
            "project_id": project_id,
            "created_by": created_by,
            "kind": kind,
            "status": "queued",
            "payload": payload,
            "stats": {},
            "error": None,
            "created_at": NOW,
            "started_at": None,
            "finished_at": None,
        }

    async def get_message(conn, org_id, message_id):
        return dict(s.draft) if (org_id, message_id) == (ORG, DRAFT) else None

    async def update_message(conn, org_id, message_id, values):
        s.draft |= values

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        s.events.append((kind, data))

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audits.append((entity, action, kw))

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    monkeypatch.setattr(opportunity_queries, "get_opportunity", get_opportunity)
    monkeypatch.setattr(opportunity_queries, "add_event", add_event)
    monkeypatch.setattr(routes, "blocked_reason", blocked_reason)
    monkeypatch.setattr(candidate_queries, "get_pick", get_pick)
    monkeypatch.setattr(run_queries, "create_run", create_run)

    async def get_draft(conn, org_id, opportunity_id):
        return dict(s.draft)

    monkeypatch.setattr(queries, "get_draft", get_draft)
    monkeypatch.setattr(queries, "get_message", get_message)
    monkeypatch.setattr(queries, "update_message", update_message)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    return s


START = f"/opportunities/{OPP}/draft"
EDIT = f"/drafts/{DRAFT}"


async def test_start_queues_the_run(client: AsyncClient, store: Store) -> None:
    res = await client.post(START, headers=headers())
    assert res.status_code == 201, res.text
    assert store.runs == [("outreach_draft", {"opportunity_id": str(OPP)})]


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"pick": None}, "Pick a candidate"),
        ({"blocked": "This company is restricted"}, "restricted"),
    ],
)
async def test_start_refusals(
    client: AsyncClient, store: Store, change: dict, detail: str
) -> None:
    for key, value in change.items():
        setattr(store, key, value)
    res = await client.post(START, headers=headers())
    assert res.status_code == 409 and detail in res.json()["detail"]
    assert store.runs == []


async def test_edit_reruns_the_checks(client: AsyncClient, store: Store) -> None:
    res = await client.patch(
        EDIT,
        json={"body": "They took ARR to £40m. Call 07700 900123."},
        headers=headers(),
    )
    assert res.status_code == 200, res.text
    flags = res.json()["flags"]
    assert [(f["text"], f["reason"]) for f in flags] == [
        ("07700 900123", "contact_details"),
        ("£40m", "not_in_facts"),
    ]
    assert res.json()["edited_at"] is not None
    assert store.events == [("draft_edited", {"flags": 2})]
    [(entity, action, kw)] = store.audits
    assert (entity, action) == ("opportunity", "edit_draft")
    # The audit row holds no text from the email.
    assert "£40m" not in str(kw) and "ARR" not in str(kw)


async def test_a_fixed_edit_clears_the_flags(client: AsyncClient, store: Store) -> None:
    store.draft["flags"] = [{"text": "£45m", "reason": "not_in_facts"}]
    res = await client.patch(
        EDIT, json={"body": "They took ARR to £30m."}, headers=headers()
    )
    assert res.json()["flags"] == []


async def test_empty_edit_is_refused(client: AsyncClient, store: Store) -> None:
    assert (
        await client.patch(EDIT, json={"body": "   "}, headers=headers())
    ).status_code == 422
    assert (await client.patch(EDIT, json={}, headers=headers())).status_code == 422


async def test_edit_rights_and_switch(client: AsyncClient, store: Store) -> None:
    assert (
        await client.patch(EDIT, json={"body": "x y"}, headers=headers(OUTSIDER))
    ).status_code == 403
    assert (await client.post(START, headers=headers(OUTSIDER))).status_code == 403
    store.is_demo = False
    assert (
        await client.patch(EDIT, json={"body": "x y"}, headers=headers())
    ).status_code == 404
    assert (await client.post(START, headers=headers())).status_code == 404
    assert (
        await client.patch(f"/drafts/{uuid4()}", json={"body": "x"}, headers=headers())
    ).status_code == 404


@pytest.mark.parametrize("status", ["pending", "approved", "sent"])
async def test_cannot_redraft_once_submitted(
    client: AsyncClient, store: Store, status: str
) -> None:
    store.draft["status"] = status
    res = await client.post(START, headers=headers())
    assert res.status_code == 409 and "already been submitted" in res.json()["detail"]
    assert store.runs == []
