from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.config import get_settings
from app.features.contacts import queries as contact_queries
from app.features.opportunities import queries as opportunity_queries
from app.features.outreach import approval, queries
from app.features.outreach import routes as outreach_routes
from app.features.projects import queries as project_queries
from app.features.tasks import sequence, stops
from app.integrations import mail
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
MEMBER = uuid4()
OUTSIDER = uuid4()
PROJECT = uuid4()
OPP = uuid4()
MSG = uuid4()
CONTACT = uuid4()
NOW = datetime(2026, 11, 24, tzinfo=UTC)


def headers(uid: UUID = MEMBER) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


class Store:
    def __init__(self) -> None:
        self.is_demo = True
        self.blocked: str | None = None
        self.contact_id: UUID | None = CONTACT
        self.contact_email = "isolde@brightvault.example"
        self.send_fails = False
        self.sent: list[tuple] = []
        self.events: list[str] = []
        self.audits: list[str] = []
        self.after_sends: list[str] = []
        self.stop: tuple[str, str] | None = None
        self.first_message_id: str | None = None
        self.msg = {
            "id": MSG,
            "opportunity_id": OPP,
            "kind": "first_touch",
            "status": "draft",
            "subject": "A COO who has launched ISAs before",
            "body": "Hello Isolde,\n\nThey took an ISA live.",
            "facts": [{"id": "F1", "kind": "achievement", "text": "Took an ISA live"}],
            "flags": [],
            "contact_id": None,
            "candidate_id": None,
            "edited_at": None,
            "submitted_at": None,
            "decided_at": None,
            "decision_comment": None,
            "sent_at": None,
            "send_error": None,
            "created_at": NOW,
            "updated_at": NOW,
        }


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    s = Store()
    monkeypatch.setattr(get_settings(), "people_features_enabled", True)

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
        return {
            "id": OPP,
            "project_id": PROJECT,
            "company_id": uuid4(),
            "company_name": "Brightvault",
            "company_domain": "brightvault.example",
            "vacancy_title": "Chief Operating Officer",
            "contact_id": s.contact_id,
        }

    s.unsubscribed = None

    async def get_contact(conn, org_id, cid):
        if cid != CONTACT:
            return None
        return {
            "id": CONTACT,
            "full_name": "Isolde Brannigan",
            "job_title": "CEO",
            "email": s.contact_email,
            "unsubscribed_at": s.unsubscribed,
        }

    async def blocked_reason(conn, org_id, domain, name):
        return s.blocked

    async def get_message(conn, org_id, message_id):
        return dict(s.msg) if (org_id, message_id) == (ORG, MSG) else None

    async def update_message(conn, org_id, message_id, values):
        s.msg |= values

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        s.events.append(kind)

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        assert "Hello" not in str(kw) and "ISA" not in str(kw)
        s.audits.append(action)

    async def send_email(to, subject, body, headers=None):
        if s.send_fails:
            raise RuntimeError(
                "The mail server did not take the email (ConnectionRefusedError)"
            )
        s.sent.append((to, subject, headers))
        return "<abc@hiringradar.example>"

    async def after_send(conn, org_id, msg, opportunity_id, sent_at, actor_id):
        s.after_sends.append(msg["kind"])

    async def apply_stops(conn, org_id, o, actor_id=None):
        if s.stop:
            s.msg["status"] = "stopped"
        return s.stop

    async def get_draft(conn, org_id, opportunity_id):
        return {"smtp_message_id": s.first_message_id}

    monkeypatch.setattr(sequence, "after_send", after_send)
    monkeypatch.setattr(stops, "apply_stops", apply_stops)
    monkeypatch.setattr(queries, "get_draft", get_draft)
    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    monkeypatch.setattr(opportunity_queries, "get_opportunity", get_opportunity)
    monkeypatch.setattr(opportunity_queries, "add_event", add_event)
    monkeypatch.setattr(contact_queries, "get_contact", get_contact)
    monkeypatch.setattr(approval, "blocked_reason", blocked_reason)
    monkeypatch.setattr(queries, "get_message", get_message)
    monkeypatch.setattr(queries, "update_message", update_message)
    monkeypatch.setattr(mail, "send_email", send_email)
    monkeypatch.setattr(approval, "write_audit", write_audit)
    monkeypatch.setattr(outreach_routes, "write_audit", write_audit)
    return s


def url(action: str) -> str:
    return f"/drafts/{MSG}/{action}"


async def test_submit_approve_and_send(client: AsyncClient, store: Store) -> None:
    submitted = await client.post(url("submit"), headers=headers())
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "pending" and submitted.json()["submitted_at"]
    approved = await client.post(url("approve"), headers=headers())
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "sent" and body["sent_at"] and body["send_error"] is None
    assert store.msg["smtp_message_id"] == "<abc@hiringradar.example>"
    assert store.msg["contact_id"] == CONTACT and store.msg["decided_by"] == MEMBER
    [(to, subject, sent_headers)] = store.sent
    assert to == "isolde@brightvault.example"
    assert sent_headers == {"X-Hiring-Radar-Opportunity": str(OPP)}
    assert store.events == ["draft_submitted", "draft_approved", "email_sent"]
    assert store.audits == ["submit_draft", "approve_draft", "send_email"]
    assert store.after_sends == ["first_touch"]


@pytest.mark.parametrize(
    ("change", "detail"),
    [
        ({"flags": [{"text": "£45m", "reason": "not_in_facts"}]}, "flagged"),
        ({"status": "pending"}, "Only a draft"),
    ],
)
async def test_submit_refusals(
    client: AsyncClient, store: Store, change: dict, detail: str
) -> None:
    store.msg |= change
    res = await client.post(url("submit"), headers=headers())
    assert res.status_code == 409 and detail in res.json()["detail"]


async def test_submit_refused_at_a_blocked_company(
    client: AsyncClient, store: Store
) -> None:
    store.blocked = "This company is on the do-not-contact list"
    res = await client.post(url("submit"), headers=headers())
    assert res.status_code == 409 and store.msg["status"] == "draft"


@pytest.mark.parametrize(
    ("setup", "detail"),
    [
        ({"contact_id": None}, "Find a contact"),
        ({"contact_email": "isolde@brightvault.com"}, ".example"),
        ({"blocked": "This company is restricted"}, "restricted"),
    ],
)
async def test_approve_rechecks_before_sending(
    client: AsyncClient, store: Store, setup: dict, detail: str
) -> None:
    store.msg["status"] = "pending"
    for key, value in setup.items():
        setattr(store, key, value)
    res = await client.post(url("approve"), headers=headers())
    assert res.status_code == 409 and detail in res.json()["detail"]
    assert store.sent == [] and store.msg["status"] == "pending"


async def test_a_failed_send_can_be_retried(client: AsyncClient, store: Store) -> None:
    store.msg["status"] = "pending"
    store.send_fails = True
    failed = await client.post(url("approve"), headers=headers())
    assert failed.json()["status"] == "approved"
    assert "ConnectionRefusedError" in failed.json()["send_error"]
    assert store.events[-1] == "send_failed"
    store.send_fails = False
    retried = await client.post(url("send"), headers=headers())
    assert retried.json()["status"] == "sent" and retried.json()["send_error"] is None
    again = await client.post(url("send"), headers=headers())
    assert again.status_code == 409


async def test_reject_then_edit_reopens_the_draft(
    client: AsyncClient, store: Store
) -> None:
    store.msg["status"] = "pending"
    assert (
        await client.post(url("reject"), json={"comment": ""}, headers=headers())
    ).status_code == 422
    rejected = await client.post(
        url("reject"),
        json={"comment": "  Too long, cut  the second paragraph "},
        headers=headers(),
    )
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["decision_comment"] == "Too long, cut the second paragraph"
    assert (await client.post(url("submit"), headers=headers())).status_code == 409
    edited = await client.patch(
        f"/drafts/{MSG}", json={"body": "Hello Isolde,\n\nShorter."}, headers=headers()
    )
    assert edited.status_code == 200 and edited.json()["status"] == "draft"
    assert (await client.post(url("submit"), headers=headers())).json()[
        "status"
    ] == "pending"


@pytest.mark.parametrize("status", ["pending", "approved", "sent"])
async def test_no_edits_once_submitted(
    client: AsyncClient, store: Store, status: str
) -> None:
    store.msg["status"] = status
    res = await client.patch(f"/drafts/{MSG}", json={"body": "x y"}, headers=headers())
    assert res.status_code == 409


async def test_rights_and_switch(client: AsyncClient, store: Store) -> None:
    assert (
        await client.post(url("submit"), headers=headers(OUTSIDER))
    ).status_code == 403
    store.is_demo = False
    for action in ("submit", "approve", "send"):
        assert (await client.post(url(action), headers=headers())).status_code == 404
    assert (await client.get("/outreach", headers=headers())).status_code == 404
    assert store.sent == []


async def test_queue_lists_by_status(
    client: AsyncClient, store: Store, monkeypatch
) -> None:
    seen: list[str] = []

    async def list_queue(conn, org_id, status):
        assert org_id == ORG
        seen.append(status)
        return []

    monkeypatch.setattr(queries, "list_queue", list_queue)
    assert (await client.get("/outreach", headers=headers(OUTSIDER))).status_code == 200
    await client.get("/outreach?status=sent", headers=headers())
    assert seen == ["pending", "sent"]
    assert (
        await client.get("/outreach?status=draft", headers=headers())
    ).status_code == 422


async def test_approve_refused_for_an_unsubscribed_contact(
    client: AsyncClient, store: Store
) -> None:
    store.msg["status"] = "pending"
    store.unsubscribed = NOW
    res = await client.post(url("approve"), headers=headers())
    assert res.status_code == 409 and "not to be emailed" in res.json()["detail"]
    assert store.sent == []


async def test_a_follow_up_is_threaded_and_moves_the_sequence(
    client: AsyncClient, store: Store
) -> None:
    store.msg |= {"status": "pending", "kind": "follow_up", "task_id": uuid4()}
    store.first_message_id = "<first@hiringradar.example>"
    res = await client.post(url("approve"), headers=headers())
    assert res.status_code == 200 and res.json()["status"] == "sent"
    [(_, _, sent_headers)] = store.sent
    assert sent_headers["In-Reply-To"] == "<first@hiringradar.example>"
    assert sent_headers["References"] == "<first@hiringradar.example>"
    assert store.after_sends == ["follow_up"]


@pytest.mark.parametrize(
    ("action", "status"),
    [("submit", "draft"), ("approve", "pending")],
)
async def test_stop_rules_end_a_follow_up_instead_of_sending(
    client: AsyncClient, store: Store, action: str, status: str
) -> None:
    store.msg |= {"status": status, "kind": "follow_up", "task_id": uuid4()}
    store.stop = ("replied", "They replied")
    res = await client.post(url(action), headers=headers())
    assert res.status_code == 200 and res.json()["status"] == "stopped"
    assert store.sent == [] and store.after_sends == []


async def test_stop_rules_do_not_touch_a_first_email(
    client: AsyncClient, store: Store
) -> None:
    store.msg["status"] = "pending"
    store.stop = ("replied", "They replied")
    res = await client.post(url("approve"), headers=headers())
    assert res.json()["status"] == "sent"
