from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.companies import queries as company_queries
from app.features.opportunities import queries, routes
from app.features.projects import queries as project_queries
from app.features.runs import queries as run_queries
from app.features.signals import queries as signal_queries
from app.features.vacancies import queries as vacancy_queries
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
MEMBER = uuid4()
OUTSIDER = uuid4()
PROJECT = uuid4()
COMPANY = uuid4()
VACANCY = uuid4()
SIGNAL = uuid4()
NOW = datetime(2026, 11, 23, tzinfo=UTC)


def headers(uid: UUID = MEMBER) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


def opportunity(**kw: Any) -> dict:
    return {
        "id": uuid4(),
        "project_id": PROJECT,
        "company_id": COMPANY,
        "company_name": "Northwind Pay",
        "company_domain": "northwindpay.example",
        "company_sector": "Payments",
        "company_size_band": "201-500 employees",
        "company_funding_stage": "Series C",
        "company_funding_note": "Series C, $90m",
        "company_funding_date": date(2026, 10, 1),
        "vacancy_id": None,
        "vacancy_title": None,
        "vacancy_status": None,
        "vacancy_url": None,
        "signal_id": None,
        "signal_kind": None,
        "signal_summary": None,
        "signal_published_at": None,
        "stage": "open",
        "hiring_manager_role": None,
        "hiring_manager_reason": None,
        "hiring_manager_confidence": None,
        "hiring_manager_alternatives": [],
        "hiring_manager_source": None,
        "created_by": MEMBER,
        "created_at": NOW,
        "updated_at": NOW,
    } | kw


class Store:
    def __init__(self) -> None:
        self.rows: dict[UUID, dict] = {}
        self.events: list[tuple] = []
        self.audits: list[tuple] = []
        self.updates: list[dict] = []
        self.runs: list[tuple] = []
        self.lose_race = False


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    s = Store()

    async def get_profile(conn, uid: UUID) -> dict:
        return {
            "id": uid,
            "org_id": ORG,
            "full_name": "Test User",
            "role": "consultant",
            "org_name": "Demo Search Partners",
        }

    async def get_project(conn, org_id, project_id):
        return {"id": project_id} if (org_id, project_id) == (ORG, PROJECT) else None

    async def list_members(conn, org_id, project_id):
        return [{"profile_id": MEMBER, "role": "owner"}]

    async def get_project_vacancy(conn, org_id, project_id, vacancy_id):
        if (org_id, project_id, vacancy_id) != (ORG, PROJECT, VACANCY):
            return None
        return {
            "id": VACANCY,
            "company_id": COMPANY,
            "company_name": "Northwind Pay",
            "title": "Chief Financial Officer",
        }

    async def get_signal(conn, org_id, signal_id):
        if (org_id, signal_id) != (ORG, SIGNAL):
            return None
        return {
            "id": SIGNAL,
            "company_id": COMPANY,
            "summary": "Opened a Berlin office.",
        }

    async def get_project_company(conn, org_id, project_id, company_id):
        return (
            {"id": COMPANY, "name": "Northwind Pay"} if company_id == COMPANY else None
        )

    def matching(project_id, vacancy_id, signal_id):
        for row in s.rows.values():
            if row["project_id"] == project_id and (
                (vacancy_id and row["vacancy_id"] == vacancy_id)
                or (signal_id and row["signal_id"] == signal_id)
            ):
                return row
        return None

    async def find_opportunity(conn, org_id, project_id, vacancy_id, signal_id):
        assert org_id == ORG
        if s.lose_race:
            s.lose_race = False
            return None
        return matching(project_id, vacancy_id, signal_id)

    async def insert_opportunity(conn, org_id, values):
        if matching(values["project_id"], values["vacancy_id"], values["signal_id"]):
            return None
        row = opportunity(**values)
        if values["vacancy_id"]:
            row |= {"vacancy_title": "Chief Financial Officer"}
        s.rows[row["id"]] = row
        return row["id"]

    async def get_opportunity(conn, org_id, opportunity_id):
        return s.rows.get(opportunity_id) if org_id == ORG else None

    async def list_project_opportunities(conn, org_id, project_id):
        return [r for r in s.rows.values() if r["project_id"] == project_id]

    async def update_opportunity(conn, org_id, opportunity_id, values):
        s.updates.append(values)
        s.rows[opportunity_id] |= values

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        s.events.append((opportunity_id, kind, data, actor_id))

    async def list_events(conn, org_id, opportunity_id):
        return [
            {
                "id": n,
                "kind": kind,
                "data": data,
                "actor_id": actor,
                "actor_name": "Test User",
                "created_at": NOW,
            }
            for n, (oid, kind, data, actor) in enumerate(s.events)
            if oid == opportunity_id
        ]

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audits.append((entity, entity_id, action, kw))

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    monkeypatch.setattr(vacancy_queries, "get_project_vacancy", get_project_vacancy)
    monkeypatch.setattr(signal_queries, "get_signal", get_signal)
    monkeypatch.setattr(company_queries, "get_project_company", get_project_company)
    for fn in (
        find_opportunity,
        insert_opportunity,
        get_opportunity,
        list_project_opportunities,
        update_opportunity,
        add_event,
        list_events,
    ):
        monkeypatch.setattr(queries, fn.__name__, fn)

    async def create_run(conn, org_id, project_id, created_by, kind, payload):
        s.runs.append((org_id, project_id, created_by, kind, payload))
        return {"id": uuid4()}

    monkeypatch.setattr(run_queries, "create_run", create_run)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    return s


def url(project: UUID = PROJECT) -> str:
    return f"/projects/{project}/opportunities"


async def test_pursue_a_vacancy(client: AsyncClient, store: Store) -> None:
    res = await client.post(url(), json={"vacancy_id": str(VACANCY)}, headers=headers())
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["company_id"] == str(COMPANY)
    assert body["vacancy_title"] == "Chief Financial Officer"
    assert body["stage"] == "open" and body["hiring_manager_role"] is None
    [(oid, kind, data, actor)] = store.events
    assert kind == "created" and data == {"vacancy_title": "Chief Financial Officer"}
    assert actor == MEMBER
    [(entity, entity_id, action, kw)] = store.audits
    assert (entity, action) == ("opportunity", "create")
    assert kw["after"]["project_id"] == PROJECT
    assert kw["after"]["company_name"] == "Northwind Pay"
    assert kw["after"]["vacancy_title"] == "Chief Financial Officer"
    assert store.runs == [(ORG, PROJECT, MEMBER, "hiring_manager", {})]


async def test_pursue_a_signal(client: AsyncClient, store: Store) -> None:
    res = await client.post(url(), json={"signal_id": str(SIGNAL)}, headers=headers())
    assert res.status_code == 201, res.text
    assert res.json()["signal_id"] == str(SIGNAL)
    assert store.events[0][2] == {"signal_summary": "Opened a Berlin office."}


async def test_pursuing_twice_returns_the_same_one(
    client: AsyncClient, store: Store
) -> None:
    body = {"vacancy_id": str(VACANCY)}
    first = await client.post(url(), json=body, headers=headers())
    again = await client.post(url(), json=body, headers=headers())
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]
    assert len(store.rows) == 1 and len(store.events) == 1
    assert len(store.runs) == 1


async def test_a_lost_race_returns_the_winner(
    client: AsyncClient, store: Store
) -> None:
    body = {"vacancy_id": str(VACANCY)}
    first = await client.post(url(), json=body, headers=headers())
    store.lose_race = True
    again = await client.post(url(), json=body, headers=headers())
    assert again.status_code == 200
    assert again.json()["id"] == first.json()["id"]
    assert len(store.events) == 1


@pytest.mark.parametrize(
    "body", [{}, {"vacancy_id": str(VACANCY), "signal_id": str(SIGNAL)}]
)
async def test_exactly_one_source(client: AsyncClient, store: Store, body) -> None:
    res = await client.post(url(), json=body, headers=headers())
    assert res.status_code == 422


@pytest.mark.parametrize(
    "body", [{"vacancy_id": str(uuid4())}, {"signal_id": str(uuid4())}]
)
async def test_source_outside_the_project_is_404(
    client: AsyncClient, store: Store, body
) -> None:
    res = await client.post(url(), json=body, headers=headers())
    assert res.status_code == 404
    assert store.rows == {}


async def test_non_member_cannot_pursue(client: AsyncClient, store: Store) -> None:
    body = {"vacancy_id": str(VACANCY)}
    res = await client.post(url(), json=body, headers=headers(OUTSIDER))
    assert res.status_code == 403
    assert store.rows == {}


async def test_list_and_get(client: AsyncClient, store: Store) -> None:
    created = await client.post(
        url(), json={"vacancy_id": str(VACANCY)}, headers=headers()
    )
    oid = created.json()["id"]
    listed = await client.get(url(), headers=headers(OUTSIDER))
    assert listed.status_code == 200 and [o["id"] for o in listed.json()] == [oid]
    one = await client.get(f"/opportunities/{oid}", headers=headers(OUTSIDER))
    assert one.status_code == 200
    assert one.json()["company_sector"] == "Payments"
    # The funding the company page shows too (25 Nov review, finding 5).
    assert one.json()["company_funding_note"] == "Series C, $90m"
    assert one.json()["company_funding_date"] == "2026-10-01"
    assert [e["kind"] for e in one.json()["events"]] == ["created"]


async def test_unknown_opportunity_and_project_are_404(
    client: AsyncClient, store: Store
) -> None:
    assert (
        await client.get(f"/opportunities/{uuid4()}", headers=headers())
    ).status_code == 404
    assert (await client.get(url(uuid4()), headers=headers())).status_code == 404


async def seeded(store: Store) -> UUID:
    row = opportunity(
        vacancy_id=VACANCY,
        hiring_manager_role="CEO",
        hiring_manager_reason="A first CFO usually reports to the CEO.",
        hiring_manager_confidence="high",
        hiring_manager_source="llm",
    )
    store.rows[row["id"]] = row
    return row["id"]


async def test_correct_the_role(client: AsyncClient, store: Store) -> None:
    oid = await seeded(store)
    res = await client.patch(
        f"/opportunities/{oid}",
        json={"hiring_manager_role": "  Founder and   CEO "},
        headers=headers(),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["hiring_manager_role"] == "Founder and CEO"
    assert body["hiring_manager_source"] == "consultant"
    assert body["hiring_manager_reason"] is None
    assert body["hiring_manager_confidence"] is None
    [event] = body["events"]
    assert event["kind"] == "hiring_manager_corrected"
    assert event["data"] == {"before": "CEO", "after": "Founder and CEO"}
    [(entity, entity_id, action, kw)] = store.audits
    assert (entity, entity_id, action) == ("opportunity", oid, "update")
    assert kw["before"]["hiring_manager_role"] == "CEO"
    assert kw["after"]["company_id"] == COMPANY


async def test_change_stage(client: AsyncClient, store: Store) -> None:
    oid = await seeded(store)
    res = await client.patch(
        f"/opportunities/{oid}", json={"stage": "lost"}, headers=headers()
    )
    assert res.status_code == 200
    assert res.json()["stage"] == "lost"
    assert store.updates == [{"stage": "lost"}]
    assert [e[1] for e in store.events] == ["stage_changed"]


async def test_unchanged_values_write_nothing(
    client: AsyncClient, store: Store
) -> None:
    oid = await seeded(store)
    body = {"hiring_manager_role": "CEO", "stage": "open"}
    res = await client.patch(f"/opportunities/{oid}", json=body, headers=headers())
    assert res.status_code == 200
    assert store.updates == [] and store.events == [] and store.audits == []


@pytest.mark.parametrize(
    "role",
    [
        "",
        "jane@northwindpay.example",
        "see https://northwindpay.example/team",
        "x" * 61,
    ],
)
async def test_role_must_be_a_job_title(
    client: AsyncClient, store: Store, role: str
) -> None:
    oid = await seeded(store)
    res = await client.patch(
        f"/opportunities/{oid}", json={"hiring_manager_role": role}, headers=headers()
    )
    assert res.status_code == 422
    assert store.updates == []


async def test_empty_patch_is_422(client: AsyncClient, store: Store) -> None:
    oid = await seeded(store)
    res = await client.patch(f"/opportunities/{oid}", json={}, headers=headers())
    assert res.status_code == 422


async def test_non_member_cannot_change(client: AsyncClient, store: Store) -> None:
    oid = await seeded(store)
    res = await client.patch(
        f"/opportunities/{oid}", json={"stage": "won"}, headers=headers(OUTSIDER)
    )
    assert res.status_code == 403
    assert store.updates == []
