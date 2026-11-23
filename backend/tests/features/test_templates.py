from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.templates import queries, routes
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
OTHER_ORG = uuid4()
CRITERIA = {"description": "UK fintech scaleups", "sectors": ["fintech"]}


class Store:
    """In-memory stand-in for the template query functions and audit log."""

    def __init__(self) -> None:
        self.profiles: dict[UUID, dict] = {}
        self.templates: dict[UUID, dict] = {}
        self.audit: list[dict] = []

    def out(self, row: dict) -> dict:
        return {**row, "created_by_name": self.profiles[row["created_by"]]["full_name"]}


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    s = Store()

    async def get_profile(conn: object, uid: UUID) -> dict | None:
        return s.profiles.get(uid)

    async def create_template(conn, org_id, created_by, values) -> UUID | None:
        if any(
            t["org_id"] == org_id and t["name"] == values["name"]
            for t in s.templates.values()
        ):
            return None
        now = datetime.now(UTC)
        tid = uuid4()
        s.templates[tid] = {
            "id": tid,
            "org_id": org_id,
            "created_by": created_by,
            "created_at": now,
            "updated_at": now,
            **values,
        }
        return tid

    async def list_templates(conn, org_id) -> list[dict]:
        rows = [t for t in s.templates.values() if t["org_id"] == org_id]
        return [s.out(t) for t in sorted(rows, key=lambda t: t["name"])]

    async def get_template(conn, org_id, tid) -> dict | None:
        t = s.templates.get(tid)
        return s.out(t) if t and t["org_id"] == org_id else None

    async def name_taken(conn, org_id, name, tid) -> bool:
        return any(
            t["org_id"] == org_id and t["name"] == name and t["id"] != tid
            for t in s.templates.values()
        )

    async def update_template(conn, org_id, tid, values) -> None:
        s.templates[tid].update(values, updated_at=datetime.now(UTC))

    async def delete_template(conn, org_id, tid) -> None:
        del s.templates[tid]

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audit.append({"entity": entity, "action": action, "actor_id": actor_id, **kw})

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    for fn in (
        create_template,
        list_templates,
        get_template,
        name_taken,
        update_template,
        delete_template,
    ):
        monkeypatch.setattr(queries, fn.__name__, fn)
    return s


def add_user(store: Store, role: str = "consultant", org_id: UUID = ORG) -> dict:
    uid = uuid4()
    store.profiles[uid] = {
        "id": uid,
        "org_id": org_id,
        "full_name": f"User {len(store.profiles)}",
        "role": role,
        "org_name": "Demo Search Partners",
    }
    return {"Authorization": f"Bearer {make_token(uid)}"}


async def create(client: AsyncClient, user: dict, name: str = "UK fintech") -> dict:
    body = {"name": name, "criteria": CRITERIA}
    response = await client.post("/templates", json=body, headers=user)
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_and_list(client: AsyncClient, store: Store) -> None:
    user = add_user(store)
    created = await create(client, user, "  UK fintech  ")
    assert created["name"] == "UK fintech"
    assert created["created_by_name"] == "User 0"
    # Stored with every criteria field filled in.
    assert created["criteria"]["workplace_models"] == []
    assert store.audit[-1]["action"] == "create"
    assert store.audit[-1]["after"]["name"] == "UK fintech"

    # Anyone in the org sees it; another org does not.
    colleague = add_user(store)
    listed = await client.get("/templates", headers=colleague)
    assert [t["name"] for t in listed.json()] == ["UK fintech"]
    outsider = add_user(store, org_id=OTHER_ORG)
    assert (await client.get("/templates", headers=outsider)).json() == []


async def test_duplicate_name_is_refused(client: AsyncClient, store: Store) -> None:
    user = add_user(store)
    await create(client, user)
    body = {"name": "UK fintech", "criteria": CRITERIA}
    response = await client.post("/templates", json=body, headers=user)
    assert response.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"name": " ", "criteria": CRITERIA},
        {"name": "X", "criteria": {**CRITERIA, "ownership": ["family"]}},
        {"name": "X", "criteria": {"sectors": ["fintech"]}},
    ],
)
async def test_create_rejects_invalid_input(
    client: AsyncClient, store: Store, body: dict
) -> None:
    response = await client.post("/templates", json=body, headers=add_user(store))
    assert response.status_code == 422


async def test_creator_renames_and_replaces_criteria(
    client: AsyncClient, store: Store
) -> None:
    user = add_user(store)
    template = await create(client, user)
    criteria = {**CRITERIA, "workplace_models": ["remote"]}
    response = await client.patch(
        f"/templates/{template['id']}",
        json={"name": "UK fintech remote", "criteria": criteria},
        headers=user,
    )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "UK fintech remote"
    assert response.json()["criteria"]["workplace_models"] == ["remote"]
    audit = store.audit[-1]
    assert audit["action"] == "update"
    assert audit["before"]["name"] == "UK fintech"
    assert audit["after"]["criteria"]["workplace_models"] == ["remote"]

    # A criteria-only change still names the template in before.
    await client.patch(
        f"/templates/{template['id']}", json={"criteria": CRITERIA}, headers=user
    )
    assert store.audit[-1]["before"]["name"] == "UK fintech remote"
    assert "name" not in store.audit[-1]["after"]


async def test_rename_to_a_taken_name_is_refused(
    client: AsyncClient, store: Store
) -> None:
    user = add_user(store)
    await create(client, user, "A")
    template = await create(client, user, "B")
    url = f"/templates/{template['id']}"
    response = await client.patch(url, json={"name": "A"}, headers=user)
    assert response.status_code == 409
    # Keeping its own name is not a clash.
    response = await client.patch(url, json={"name": "B"}, headers=user)
    assert response.status_code == 200


async def test_only_creator_or_admin_can_change(
    client: AsyncClient, store: Store
) -> None:
    template = await create(client, add_user(store))
    url = f"/templates/{template['id']}"
    colleague = add_user(store)
    assert (
        await client.patch(url, json={"name": "Mine"}, headers=colleague)
    ).status_code == 403
    assert (await client.delete(url, headers=colleague)).status_code == 403

    admin = add_user(store, role="admin")
    response = await client.patch(url, json={"name": "Renamed"}, headers=admin)
    assert response.status_code == 200
    assert (await client.delete(url, headers=admin)).status_code == 204
    assert store.templates == {}
    assert store.audit[-1]["action"] == "delete"
    assert store.audit[-1]["before"]["name"] == "Renamed"


async def test_other_org_template_is_not_found(
    client: AsyncClient, store: Store
) -> None:
    template = await create(client, add_user(store))
    outsider = add_user(store, role="admin", org_id=OTHER_ORG)
    url = f"/templates/{template['id']}"
    assert (
        await client.patch(url, json={"name": "X"}, headers=outsider)
    ).status_code == 404
    assert (await client.delete(url, headers=outsider)).status_code == 404


async def test_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/templates")).status_code == 401
