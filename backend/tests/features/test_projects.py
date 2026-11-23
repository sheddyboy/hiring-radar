from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.projects import queries, routes
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
OTHER_ORG = uuid4()
CRITERIA = {"description": "UK fintech scaleups", "sectors": ["fintech"]}


class Store:
    """In-memory stand-in for the projects query functions and audit log."""

    def __init__(self) -> None:
        self.profiles: dict[UUID, dict] = {}
        self.projects: dict[UUID, dict] = {}
        self.members: list[dict] = []
        self.audit: list[dict] = []


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    s = Store()

    async def get_profile(conn: object, uid: UUID) -> dict | None:
        return s.profiles.get(uid)

    async def create_project(conn: object, org_id: UUID, owner_id: UUID, values):
        now = datetime.now(UTC)
        project = {
            "id": uuid4(),
            "org_id": org_id,
            "owner_id": owner_id,
            "status": "active",
            "created_at": now,
            "updated_at": now,
            **values,
        }
        s.projects[project["id"]] = project
        await add_member(conn, org_id, project["id"], owner_id, "owner")
        return dict(project)

    async def list_projects(conn: object, org_id: UUID, status=None) -> list[dict]:
        return [
            dict(p)
            for p in s.projects.values()
            if p["org_id"] == org_id and status in (None, p["status"])
        ]

    async def get_project(conn: object, org_id: UUID, pid: UUID) -> dict | None:
        p = s.projects.get(pid)
        return dict(p) if p and p["org_id"] == org_id else None

    async def update_project(conn, org_id, pid, values, criteria_changed=False):
        p = s.projects.get(pid)
        if not p or p["org_id"] != org_id:
            return None
        p.update(values, updated_at=datetime.now(UTC))
        if criteria_changed:
            p["criteria_changed_at"] = datetime.now(UTC)
        return dict(p)

    async def list_members(conn: object, org_id: UUID, pid: UUID) -> list[dict]:
        return [
            {**m, "full_name": s.profiles[m["profile_id"]]["full_name"]}
            for m in s.members
            if m["project_id"] == pid and m["org_id"] == org_id
        ]

    async def add_member(conn, org_id, pid, profile_id, role="collaborator"):
        s.members.append(
            {
                "project_id": pid,
                "profile_id": profile_id,
                "org_id": org_id,
                "role": role,
            }
        )

    async def remove_member(conn, org_id, pid, profile_id) -> None:
        s.members = [
            m
            for m in s.members
            if not (m["project_id"] == pid and m["profile_id"] == profile_id)
        ]

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audit.append({"org_id": org_id, "actor_id": actor_id, "action": action, **kw})

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(routes, "get_profile", get_profile)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    for fn in (
        create_project,
        list_projects,
        get_project,
        update_project,
        list_members,
        add_member,
        remove_member,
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
    return {"Authorization": f"Bearer {make_token(uid)}", "id": uid}


def headers(user: dict) -> dict:
    return {"Authorization": user["Authorization"]}


async def create(client: AsyncClient, user: dict, **extra: Any) -> dict:
    body = {"name": "Fintech CFOs", "criteria": CRITERIA, **extra}
    response = await client.post("/projects", json=body, headers=headers(user))
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_sets_owner_and_audits(client: AsyncClient, store: Store) -> None:
    owner = add_user(store)
    body = await create(client, owner)
    assert body["owner_id"] == str(owner["id"])
    assert body["status"] == "active"
    assert body["target_volume"] == 100
    # New projects follow the org's schedule until given their own.
    assert body["search_frequency"] == "default"
    assert body["refresh_frequency"] == "default"
    assert body["run_time"] == "default"
    assert body["criteria"]["sectors"] == ["fintech"]
    assert body["criteria"]["locations"] == []
    assert body["members"] == [
        {"profile_id": str(owner["id"]), "full_name": "User 0", "role": "owner"}
    ]
    assert [a["action"] for a in store.audit] == ["create"]


@pytest.mark.parametrize(
    "body",
    [
        {"name": "X", "criteria": {}},
        {"name": "X", "criteria": {"description": ""}},
        {"name": "", "criteria": CRITERIA},
        {"name": "X", "criteria": CRITERIA, "target_volume": 0},
        {"name": "X", "criteria": CRITERIA, "search_frequency": "hourly"},
        {"name": "X", "criteria": CRITERIA, "refresh_frequency": "hourly"},
        # Discovery is never more often than daily.
        {"name": "X", "criteria": CRITERIA, "search_frequency": "every_4_hours"},
        {"name": "X", "criteria": CRITERIA, "run_time": "7am"},
        {"name": "X", "criteria": CRITERIA, "run_time": "24:00"},
    ],
)
async def test_create_rejects_invalid_input(
    client: AsyncClient, store: Store, body: dict
) -> None:
    user = add_user(store)
    response = await client.post("/projects", json=body, headers=headers(user))
    assert response.status_code == 422


async def test_list_and_filter_by_status(client: AsyncClient, store: Store) -> None:
    user = add_user(store)
    first = await create(client, user)
    await create(client, user)
    await client.patch(
        f"/projects/{first['id']}", json={"status": "paused"}, headers=headers(user)
    )
    all_rows = await client.get("/projects", headers=headers(user))
    paused = await client.get("/projects?status=paused", headers=headers(user))
    assert len(all_rows.json()) == 2
    assert [p["id"] for p in paused.json()] == [first["id"]]


async def test_project_in_other_org_is_not_found(
    client: AsyncClient, store: Store
) -> None:
    project = await create(client, add_user(store))
    outsider = add_user(store, org_id=OTHER_ORG)
    response = await client.get(f"/projects/{project['id']}", headers=headers(outsider))
    assert response.status_code == 404
    listed = await client.get("/projects", headers=headers(outsider))
    assert listed.json() == []


async def test_org_member_can_view_but_not_edit(
    client: AsyncClient, store: Store
) -> None:
    project = await create(client, add_user(store))
    other = add_user(store)
    url = f"/projects/{project['id']}"
    assert (await client.get(url, headers=headers(other))).status_code == 200
    response = await client.patch(url, json={"name": "New"}, headers=headers(other))
    assert response.status_code == 403


async def test_owner_edit_audits_before_and_after(
    client: AsyncClient, store: Store
) -> None:
    owner = add_user(store)
    project = await create(client, owner)
    response = await client.patch(
        f"/projects/{project['id']}",
        json={"name": "Renamed", "target_volume": 20, "refresh_frequency": "manual"},
        headers=headers(owner),
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"
    assert response.json()["target_volume"] == 20
    assert response.json()["refresh_frequency"] == "manual"
    audit = store.audit[-1]
    assert audit["action"] == "update"
    assert audit["before"] == {
        "name": "Fintech CFOs",
        "target_volume": 100,
        "refresh_frequency": "default",
    }
    assert audit["after"] == {
        "name": "Renamed",
        "target_volume": 20,
        "refresh_frequency": "manual",
    }


async def test_criteria_change_is_stamped_only_when_criteria_differ(
    client: AsyncClient, store: Store
) -> None:
    owner = add_user(store)
    project = await create(client, owner)
    pid = UUID(project["id"])
    # Stored before the newer fields existed: the same criteria is no change.
    store.projects[pid]["criteria"] = CRITERIA
    url = f"/projects/{pid}"
    await client.patch(url, json={"criteria": CRITERIA}, headers=headers(owner))
    assert "criteria_changed_at" not in store.projects[pid]

    criteria = {
        **CRITERIA,
        "regions": ["London"],
        "workplace_models": ["remote"],
        "ownership": ["pe_backed"],
        "exclude_role_keywords": ["SDR"],
    }
    response = await client.patch(
        url, json={"criteria": criteria}, headers=headers(owner)
    )
    assert response.status_code == 200, response.text
    assert response.json()["criteria"]["ownership"] == ["pe_backed"]
    assert "criteria_changed_at" in store.projects[pid]


async def test_criteria_rejects_unknown_fixed_values(
    client: AsyncClient, store: Store
) -> None:
    owner = add_user(store)
    for field in ("workplace_models", "ownership"):
        response = await client.post(
            "/projects",
            json={"name": "X", "criteria": {**CRITERIA, field: ["office"]}},
            headers=headers(owner),
        )
        assert response.status_code == 422


async def test_admin_can_edit_any_project(client: AsyncClient, store: Store) -> None:
    project = await create(client, add_user(store))
    admin = add_user(store, role="admin")
    response = await client.patch(
        f"/projects/{project['id']}",
        json={"status": "archived"},
        headers=headers(admin),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "archived"


async def test_clone_copies_criteria_and_sets_caller_as_owner(
    client: AsyncClient, store: Store
) -> None:
    source = await create(
        client,
        add_user(store),
        target_volume=10,
        refresh_frequency="every_4_hours",
        run_time="06:30",
    )
    await client.patch(
        f"/projects/{source['id']}",
        json={"status": "paused"},
        headers=headers(add_user(store, role="admin")),
    )
    cloner = add_user(store)
    response = await client.post(
        f"/projects/{source['id']}/clone", headers=headers(cloner)
    )
    assert response.status_code == 201
    body = response.json()
    assert body["id"] != source["id"]
    assert body["name"] == "Copy of Fintech CFOs"
    assert body["criteria"] == source["criteria"]
    assert body["target_volume"] == 10
    assert body["refresh_frequency"] == "every_4_hours"
    assert body["run_time"] == "06:30"
    assert body["status"] == "active"
    assert body["owner_id"] == str(cloner["id"])
    assert [m["role"] for m in body["members"]] == ["owner"]
    assert store.audit[-1]["action"] == "clone"
    assert store.audit[-1]["after"]["cloned_from"] == UUID(source["id"])


async def test_add_and_remove_collaborator(client: AsyncClient, store: Store) -> None:
    owner = add_user(store)
    project = await create(client, owner)
    colleague = add_user(store)
    url = f"/projects/{project['id']}/members"
    response = await client.post(
        url, json={"profile_id": str(colleague["id"])}, headers=headers(owner)
    )
    assert response.status_code == 201
    assert [m["role"] for m in response.json()["members"]] == ["owner", "collaborator"]

    # The new collaborator can now edit.
    patched = await client.patch(
        f"/projects/{project['id']}",
        json={"name": "Shared"},
        headers=headers(colleague),
    )
    assert patched.status_code == 200

    duplicate = await client.post(
        url, json={"profile_id": str(colleague["id"])}, headers=headers(owner)
    )
    assert duplicate.status_code == 409

    removed = await client.delete(f"{url}/{colleague['id']}", headers=headers(owner))
    assert removed.status_code == 204
    assert [a["action"] for a in store.audit][-1] == "remove_member"


async def test_cannot_add_profile_from_other_org(
    client: AsyncClient, store: Store
) -> None:
    owner = add_user(store)
    project = await create(client, owner)
    outsider = add_user(store, org_id=OTHER_ORG)
    response = await client.post(
        f"/projects/{project['id']}/members",
        json={"profile_id": str(outsider["id"])},
        headers=headers(owner),
    )
    assert response.status_code == 404


async def test_cannot_remove_owner(client: AsyncClient, store: Store) -> None:
    owner = add_user(store)
    project = await create(client, owner)
    response = await client.delete(
        f"/projects/{project['id']}/members/{owner['id']}", headers=headers(owner)
    )
    assert response.status_code == 409


async def test_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/projects")).status_code == 401
    response = await client.post("/projects", json={"name": "X", "criteria": CRITERIA})
    assert response.status_code == 401
