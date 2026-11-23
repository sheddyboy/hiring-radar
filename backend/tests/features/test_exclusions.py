from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.exclusions import queries, routes
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
OTHER_ORG = uuid4()


class Store:
    """In-memory stand-in for the exclusion query functions and audit log."""

    def __init__(self) -> None:
        self.profiles: dict[UUID, dict] = {}
        self.rows: dict[UUID, dict] = {}
        self.audit: list[dict] = []


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    s = Store()

    async def get_profile(conn: object, uid: UUID) -> dict | None:
        return s.profiles.get(uid)

    async def create_exclusions(conn, org_id, created_by, items) -> list[dict]:
        # Mirrors ON CONFLICT (org_id, kind, value) DO NOTHING.
        added = []
        for item in items:
            key = (org_id, item["kind"], item["value"])
            existing = {(r["org_id"], r["kind"], r["value"]) for r in s.rows.values()}
            if key in existing:
                continue
            row = {
                "id": uuid4(),
                "org_id": org_id,
                "created_by": created_by,
                "created_at": datetime.now(UTC),
                **item,
            }
            s.rows[row["id"]] = row
            added.append(dict(row))
        return added

    async def list_exclusions(conn, org_id, kind=None, category=None) -> list[dict]:
        return [
            dict(r)
            for r in s.rows.values()
            if r["org_id"] == org_id
            and kind in (None, r["kind"])
            and category in (None, r["category"])
        ]

    async def delete_exclusion(conn, org_id, exclusion_id) -> dict | None:
        row = s.rows.get(exclusion_id)
        if row is None or row["org_id"] != org_id:
            return None
        return s.rows.pop(exclusion_id)

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audit.append({"entity_id": entity_id, "action": action, **kw})

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    for fn in (create_exclusions, list_exclusions, delete_exclusion):
        monkeypatch.setattr(queries, fn.__name__, fn)
    return s


def add_user(store: Store, role: str = "consultant", org_id: UUID = ORG) -> dict:
    uid = uuid4()
    store.profiles[uid] = {
        "id": uid,
        "org_id": org_id,
        "full_name": "Test User",
        "role": role,
        "org_name": "Demo Search Partners",
    }
    return {"Authorization": f"Bearer {make_token(uid)}"}


async def add(
    client: AsyncClient, user: dict, kind: str, value: str, **extra: str
) -> dict:
    body = {"kind": kind, "value": value, "reason": "Existing client", **extra}
    response = await client.post("/exclusions", json=body, headers=user)
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_normalises_and_audits(client: AsyncClient, store: Store) -> None:
    user = add_user(store)
    body = await add(client, user, "domain", "https://www.Acme.com/about")
    assert body["value"] == "acme.com"
    assert body["category"] == "client"
    assert body["reason"] == "Existing client"
    assert store.audit == [
        {
            "entity_id": UUID(body["id"]),
            "action": "create",
            "after": {
                "kind": "domain",
                "value": "acme.com",
                "category": "client",
                "reason": "Existing client",
            },
        }
    ]


async def test_duplicate_is_conflict(client: AsyncClient, store: Store) -> None:
    user = add_user(store)
    await add(client, user, "domain", "acme.com")
    body = {"kind": "domain", "value": "www.acme.com"}
    response = await client.post("/exclusions", json=body, headers=user)
    assert response.status_code == 409
    assert len(store.audit) == 1


async def test_same_value_allowed_in_other_org(
    client: AsyncClient, store: Store
) -> None:
    await add(client, add_user(store), "company", "Acme")
    await add(client, add_user(store, org_id=OTHER_ORG), "company", "Acme")
    assert len(store.rows) == 2


async def test_bulk_skips_duplicates(client: AsyncClient, store: Store) -> None:
    user = add_user(store)
    await add(client, user, "domain", "acme.com")
    items = [
        {"kind": "domain", "value": "ACME.com"},
        {"kind": "domain", "value": "globex.com"},
        {"kind": "domain", "value": "www.globex.com"},
        {"kind": "company", "value": "Initech"},
    ]
    response = await client.post(
        "/exclusions/bulk", json={"items": items}, headers=user
    )
    assert response.status_code == 201
    body = response.json()
    assert (body["added"], body["skipped"]) == (2, 2)
    assert {i["value"] for i in body["items"]} == {"globex.com", "Initech"}
    assert [a["after"].get("bulk") for a in store.audit] == [None, True, True]


async def test_list_scoped_to_org_and_filtered(
    client: AsyncClient, store: Store
) -> None:
    user = add_user(store)
    await add(client, user, "domain", "acme.com")
    await add(client, user, "company", "Initech")
    await add(client, add_user(store, org_id=OTHER_ORG), "company", "Globex")
    all_rows = (await client.get("/exclusions", headers=user)).json()
    domains = (await client.get("/exclusions?kind=domain", headers=user)).json()
    assert {r["value"] for r in all_rows} == {"acme.com", "Initech"}
    assert [r["value"] for r in domains] == ["acme.com"]
    bad = await client.get("/exclusions?kind=person", headers=user)
    assert bad.status_code == 422


async def test_list_filtered_by_category(client: AsyncClient, store: Store) -> None:
    user = add_user(store)
    await add(client, user, "company", "Acme")
    await add(client, user, "company", "Initech", category="do_not_contact")
    response = await client.get("/exclusions?category=do_not_contact", headers=user)
    rows = response.json()
    assert [(r["value"], r["category"]) for r in rows] == [
        ("Initech", "do_not_contact")
    ]
    bad = await client.get("/exclusions?category=friend", headers=user)
    assert bad.status_code == 422


async def test_consultant_cannot_delete(client: AsyncClient, store: Store) -> None:
    user = add_user(store)
    row = await add(client, user, "company", "Acme")
    response = await client.delete(f"/exclusions/{row['id']}", headers=user)
    assert response.status_code == 403
    assert len(store.rows) == 1


async def test_admin_deletes_and_audits(client: AsyncClient, store: Store) -> None:
    row = await add(client, add_user(store), "company", "Acme")
    admin = add_user(store, role="admin")
    response = await client.delete(f"/exclusions/{row['id']}", headers=admin)
    assert response.status_code == 204
    assert store.rows == {}
    assert store.audit[-1]["action"] == "delete"
    assert store.audit[-1]["before"]["value"] == "Acme"


async def test_admin_cannot_delete_other_org(client: AsyncClient, store: Store) -> None:
    row = await add(client, add_user(store), "company", "Acme")
    outsider = add_user(store, role="admin", org_id=OTHER_ORG)
    response = await client.delete(f"/exclusions/{row['id']}", headers=outsider)
    assert response.status_code == 404
    assert len(store.rows) == 1


async def test_requires_auth(client: AsyncClient, store: Store) -> None:
    assert (await client.get("/exclusions")).status_code == 401
