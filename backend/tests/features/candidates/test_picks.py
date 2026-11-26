from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.config import get_settings
from app.features.candidates import picks, queries
from app.features.opportunities import queries as opportunity_queries
from app.features.projects import queries as project_queries
from app.features.runs import queries as run_queries
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
MEMBER = uuid4()
OUTSIDER = uuid4()
PROJECT = uuid4()
OPP = uuid4()
ACTIVE = uuid4()
ARCHIVED = uuid4()
NOW = datetime(2026, 11, 24, tzinfo=UTC)


def headers(uid: UUID = MEMBER) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


class Store:
    def __init__(self) -> None:
        self.is_demo = True
        self.pick: dict | None = None
        self.runs: list[tuple] = []
        self.run_active = False
        self.events: list[tuple] = []
        self.audits: list[tuple] = []


def candidate(cid: UUID, status: str) -> dict:
    return {
        "id": cid,
        "headline": f"profile {status}",
        "current_title": "COO",
        "status": status,
    }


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
            "vacancy_title": "Chief Operating Officer",
        }

    async def create_run(conn, org_id, project_id, created_by, kind, payload):
        if s.run_active:
            return None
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

    async def get_candidate(conn, org_id, cid):
        return {
            ACTIVE: candidate(ACTIVE, "active"),
            ARCHIVED: candidate(ARCHIVED, "archived"),
        }.get(cid)

    async def get_pick(conn, org_id, opportunity_id):
        return s.pick

    async def save_pick(conn, org_id, opportunity_id, values, over_consultant):
        assert over_consultant is True
        c = await get_candidate(conn, org_id, values["candidate_id"])
        s.pick = {
            "candidate_id": c["id"],
            "headline": c["headline"],
            "current_title": c["current_title"],
            "status": c["status"],
        } | {k: values[k] for k in ("score", "reasons", "source")}
        return True

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        s.events.append((kind, data))

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audits.append((entity, action, kw))

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    monkeypatch.setattr(opportunity_queries, "get_opportunity", get_opportunity)
    monkeypatch.setattr(opportunity_queries, "add_event", add_event)
    monkeypatch.setattr(run_queries, "create_run", create_run)
    for fn in (get_candidate, get_pick, save_pick):
        monkeypatch.setattr(queries, fn.__name__, fn)
    monkeypatch.setattr(picks, "write_audit", write_audit)
    return s


MATCH = f"/opportunities/{OPP}/candidate/match"
CHOOSE = f"/opportunities/{OPP}/candidate"


async def test_match_queues_the_run(client: AsyncClient, store: Store) -> None:
    res = await client.post(MATCH, headers=headers())
    assert res.status_code == 201, res.text
    assert store.runs == [("candidate_match", {"opportunity_id": str(OPP)})]
    store.run_active = True
    assert (await client.post(MATCH, headers=headers())).status_code == 409


async def test_consultant_chooses(client: AsyncClient, store: Store) -> None:
    res = await client.put(
        CHOOSE, json={"candidate_id": str(ACTIVE)}, headers=headers()
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert (
        body["source"] == "consultant"
        and body["score"] is None
        and body["reasons"] == []
    )
    assert store.events == [
        (
            "candidate_chosen",
            {"candidate_id": str(ACTIVE), "headline": "profile active"},
        )
    ]
    [(entity, action, kw)] = store.audits
    assert (entity, action) == ("opportunity", "choose_candidate")
    assert kw["after"]["headline"] == "profile active"


@pytest.mark.parametrize("cid", [ARCHIVED, uuid4()])
async def test_only_active_candidates_can_be_chosen(
    client: AsyncClient, store: Store, cid: UUID
) -> None:
    res = await client.put(CHOOSE, json={"candidate_id": str(cid)}, headers=headers())
    assert res.status_code == 422 and store.pick is None


async def test_non_member_cannot_match_or_choose(
    client: AsyncClient, store: Store
) -> None:
    assert (await client.post(MATCH, headers=headers(OUTSIDER))).status_code == 403
    res = await client.put(
        CHOOSE, json={"candidate_id": str(ACTIVE)}, headers=headers(OUTSIDER)
    )
    assert res.status_code == 403 and store.runs == []


async def test_not_there_outside_a_demo_org(client: AsyncClient, store: Store) -> None:
    store.is_demo = False
    assert (await client.post(MATCH, headers=headers())).status_code == 404
    res = await client.put(
        CHOOSE, json={"candidate_id": str(ACTIVE)}, headers=headers()
    )
    assert res.status_code == 404 and store.runs == []
