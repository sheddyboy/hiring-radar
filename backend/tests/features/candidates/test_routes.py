from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.config import get_settings
from app.features.candidates import queries, routes
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
CREATOR = uuid4()
OTHER = uuid4()
ADMIN = uuid4()
NOW = datetime(2026, 11, 24, tzinfo=UTC)
NEW = {
    "headline": "COO who launched regulated products at a consumer fintech",
    "current_title": "Chief Operating Officer",
    "seniority": "executive",
    "sectors": ["Fintech"],
    "achievements": ["Took an investing product live with the regulator"],
}


def headers(uid: UUID = CREATOR) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


class Store:
    def __init__(self) -> None:
        self.is_demo = True
        self.rows: dict[UUID, dict] = {}
        self.audits: list[tuple] = []


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    s = Store()
    monkeypatch.setattr(get_settings(), "people_features_enabled", True)

    async def get_profile(conn, uid):
        return {
            "id": uid,
            "org_id": ORG,
            "full_name": "Demo Consultant",
            "role": "admin" if uid == ADMIN else "consultant",
            "org_name": "Demo Search Partners",
            "org_is_demo": s.is_demo,
        }

    async def list_candidates(conn, org_id, status="active"):
        assert org_id == ORG
        return [r for r in s.rows.values() if r["status"] == status]

    async def get_candidate(conn, org_id, candidate_id):
        return s.rows.get(candidate_id) if org_id == ORG else None

    async def create_candidate(conn, org_id, created_by, values):
        cid = uuid4()
        defaults: dict[str, Any] = {
            "locations": [],
            "summary": "",
            "availability": "open_to_offers",
        }
        s.rows[cid] = (
            defaults
            | values
            | {
                "id": cid,
                "status": "active",
                "created_by": created_by,
                "created_at": NOW,
                "updated_at": NOW,
            }
        )
        return cid

    async def update_candidate(conn, org_id, candidate_id, values):
        s.rows[candidate_id] |= values

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audits.append((entity, action, kw))

    monkeypatch.setattr(auth, "get_profile", get_profile)
    for fn in (list_candidates, get_candidate, create_candidate, update_candidate):
        monkeypatch.setattr(queries, fn.__name__, fn)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    return s


async def make(client: AsyncClient) -> str:
    res = await client.post("/candidates", json=NEW, headers=headers())
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def test_create_and_list(client: AsyncClient, store: Store) -> None:
    cid = await make(client)
    listed = await client.get("/candidates", headers=headers(OTHER))
    assert [c["id"] for c in listed.json()] == [cid]
    [(entity, action, kw)] = store.audits
    assert (entity, action) == ("candidate", "create")
    # Only the headline is audited, not the profile.
    assert kw["after"] == {"headline": NEW["headline"]}


async def test_contact_details_are_refused(client: AsyncClient, store: Store) -> None:
    body = NEW | {"summary": "Reach her on 07700 900123"}
    res = await client.post("/candidates", json=body, headers=headers())
    assert res.status_code == 422
    assert store.rows == {}


async def test_only_creator_or_admin_edits(client: AsyncClient, store: Store) -> None:
    cid = await make(client)
    url = f"/candidates/{cid}"
    other = await client.patch(url, json={"summary": "x"}, headers=headers(OTHER))
    assert other.status_code == 403
    mine = await client.patch(url, json={"summary": "Board-ready."}, headers=headers())
    assert mine.status_code == 200 and mine.json()["summary"] == "Board-ready."
    admin = await client.patch(
        url, json={"availability": "available"}, headers=headers(ADMIN)
    )
    assert admin.status_code == 200 and admin.json()["availability"] == "available"
    assert store.audits[-1][2]["after"]["fields"] == ["availability"]


async def test_archive_and_restore(client: AsyncClient, store: Store) -> None:
    cid = await make(client)
    archived = await client.post(f"/candidates/{cid}/archive", headers=headers())
    assert archived.json()["status"] == "archived"
    assert (await client.get("/candidates", headers=headers())).json() == []
    in_archive = await client.get("/candidates?status=archived", headers=headers())
    assert [c["id"] for c in in_archive.json()] == [cid]
    again = await client.post(f"/candidates/{cid}/archive", headers=headers())
    assert again.status_code == 200 and len(store.audits) == 2
    restored = await client.post(f"/candidates/{cid}/restore", headers=headers())
    assert restored.json()["status"] == "active"
    assert (
        await client.post(f"/candidates/{cid}/archive", headers=headers(OTHER))
    ).status_code == 403


async def test_unknown_candidate_is_404(client: AsyncClient, store: Store) -> None:
    res = await client.patch(
        f"/candidates/{uuid4()}", json={"summary": "x"}, headers=headers()
    )
    assert res.status_code == 404


@pytest.mark.parametrize("switch", ["not_demo", "setting_off"])
async def test_the_pool_does_not_exist_unless_allowed(
    client: AsyncClient, store: Store, monkeypatch: pytest.MonkeyPatch, switch: str
) -> None:
    cid = await make(client)
    if switch == "not_demo":
        store.is_demo = False
    else:
        monkeypatch.setattr(get_settings(), "people_features_enabled", False)
    calls = [
        client.get("/candidates", headers=headers()),
        client.post("/candidates", json=NEW, headers=headers()),
        client.patch(f"/candidates/{cid}", json={"summary": "x"}, headers=headers()),
        client.post(f"/candidates/{cid}/archive", headers=headers()),
    ]
    for call in calls:
        assert (await call).status_code == 404
    assert len(store.rows) == 1
