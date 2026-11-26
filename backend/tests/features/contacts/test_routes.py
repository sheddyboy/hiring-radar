import json
import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.config import get_settings
from app.features.candidates import queries as candidate_queries
from app.features.companies import queries as company_queries
from app.features.contacts import queries, routes
from app.features.exclusions import queries as exclusion_queries
from app.features.opportunities import queries as opportunity_queries
from app.features.opportunities import routes as opportunity_routes
from app.features.outreach import queries as outreach_queries
from app.features.projects import queries as project_queries
from app.features.replies import queries as reply_queries
from app.features.tasks import queries as task_queries
from app.integrations.contacts import fake
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
MEMBER = uuid4()
OUTSIDER = uuid4()
PROJECT = uuid4()
COMPANY = uuid4()
OTHER_COMPANY = uuid4()
OPP = uuid4()
NOW = datetime(2026, 11, 24, tzinfo=UTC)
NAMES = ("Odile Marchetti", "Bram Ostrowski", "Wren Abernathy")
PEOPLE = [
    {
        "name": "Wren Abernathy",
        "title": "Chief Financial Officer",
        "email": "wren@acme.example",
    },
    {
        "name": "Odile Marchetti",
        "title": "Co-founder & CEO",
        "email": "odile@acme.example",
    },
    {
        "name": "Bram Ostrowski",
        "title": "Chair of the Board",
        "email": "bram@acme.example",
    },
]


def headers(uid: UUID = MEMBER) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


class Store:
    def __init__(self) -> None:
        self.is_demo = True
        self.domain = "acme.example"
        self.blocked: str | None = None
        self.opportunity: dict[str, Any] = {
            "id": OPP,
            "project_id": PROJECT,
            "company_id": COMPANY,
            "company_name": "Acme",
            "company_domain": "acme.example",
            "vacancy_id": uuid4(),
            "vacancy_title": "Chief Operating Officer",
            "hiring_manager_role": "CEO",
            "hiring_manager_alternatives": ["Chair of the board"],
            "contact_id": None,
        }
        self.contacts: dict[UUID, dict] = {}
        self.events: list[tuple] = []
        self.audits: list[tuple] = []
        self.provider_calls = 0


def contact_row(company_id: UUID, person: dict, n: int = 0) -> dict:
    return {
        "id": uuid4(),
        "org_id": ORG,
        "company_id": company_id,
        "full_name": person["full_name"],
        "job_title": person["job_title"],
        "email": person["email"],
        "source": "fake",
        "provider_ref": person.get("provider_ref", f"r{n}"),
        "created_at": NOW,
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
        if (org_id, opportunity_id) != (ORG, OPP):
            return None
        return dict(s.opportunity)

    async def update_opportunity(conn, org_id, opportunity_id, values):
        s.opportunity |= values

    async def add_event(conn, org_id, opportunity_id, kind, data, actor_id):
        s.events.append((opportunity_id, kind, data))

    async def list_events(conn, org_id, opportunity_id):
        return []

    async def get_company(conn, org_id, company_id):
        if (org_id, company_id) == (ORG, COMPANY):
            return {"id": COMPANY, "name": "Acme", "domain": s.domain}
        return None

    async def blocking_exclusion(conn, org_id, domain, name, categories):
        return s.blocked if s.blocked in categories else None

    def load_people(domain):
        s.provider_calls += 1
        return ("acme", PEOPLE) if domain == "acme.example" else ("", [])

    async def upsert_contacts(conn, org_id, company_id, people, source, created_by):
        stored = []
        for n, person in enumerate(people):
            existing = next(
                (c for c in s.contacts.values() if c["email"] == person["email"]), None
            )
            row = existing or contact_row(company_id, person, n)
            s.contacts[row["id"]] = row
            stored.append(row)
        return stored

    async def list_company_contacts(conn, org_id, company_id):
        return [c for c in s.contacts.values() if c["company_id"] == company_id]

    async def get_contact(conn, org_id, contact_id):
        return s.contacts.get(contact_id) if org_id == ORG else None

    async def opportunities_with_contact(conn, org_id, contact_id):
        linked = s.opportunity["contact_id"] == contact_id
        return [{"id": OPP, "project_id": PROJECT}] if linked else []

    async def delete_contact(conn, org_id, contact_id):
        s.contacts.pop(contact_id, None)
        if s.opportunity["contact_id"] == contact_id:
            s.opportunity["contact_id"] = None
        return True

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audits.append((entity, action, kw))

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    for name, fn in {
        "get_opportunity": get_opportunity,
        "update_opportunity": update_opportunity,
        "add_event": add_event,
        "list_events": list_events,
    }.items():
        monkeypatch.setattr(opportunity_queries, name, fn)
    monkeypatch.setattr(company_queries, "get_company", get_company)
    monkeypatch.setattr(exclusion_queries, "blocking_exclusion", blocking_exclusion)
    monkeypatch.setattr(fake, "load_people", load_people)
    for name, fn in {
        "upsert_contacts": upsert_contacts,
        "list_company_contacts": list_company_contacts,
        "get_contact": get_contact,
        "opportunities_with_contact": opportunities_with_contact,
        "delete_contact": delete_contact,
    }.items():
        monkeypatch.setattr(queries, name, fn)

    async def get_pick(conn, org_id, opportunity_id):
        return None

    monkeypatch.setattr(candidate_queries, "get_pick", get_pick)
    monkeypatch.setattr(outreach_queries, "get_draft", get_pick)

    async def nothing(conn, org_id, opportunity_id):
        return []

    monkeypatch.setattr(outreach_queries, "opportunity_messages", nothing)
    monkeypatch.setattr(task_queries, "opportunity_tasks", nothing)
    monkeypatch.setattr(reply_queries, "opportunity_replies", nothing)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    monkeypatch.setattr(opportunity_routes, "write_audit", write_audit)
    return s


LOOKUP = f"/opportunities/{OPP}/contact/lookup"


def no_names(*things: Any) -> bool:
    text = json.dumps(things, default=str)
    return not any(n in text for n in NAMES) and "@acme.example" not in text


async def test_lookup_finds_the_role_then_alternatives(
    client: AsyncClient, store: Store, caplog
) -> None:
    with caplog.at_level(logging.DEBUG):
        res = await client.post(LOOKUP, headers=headers())
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["contact"]["full_name"] == "Odile Marchetti"
    assert [c["job_title"] for c in body["found"]] == [
        "Co-founder & CEO",
        "Chair of the Board",
    ]
    assert store.opportunity["contact_id"] == UUID(body["contact"]["id"])
    [(_, kind, data)] = store.events
    assert kind == "contact_found" and data["found"] == 2
    assert data["job_title"] == "Co-founder & CEO"
    [(entity, action, kw)] = store.audits
    assert (entity, action) == ("opportunity", "find_contact")
    # Names and emails stay out of events, audit rows and logs.
    assert no_names(store.events, store.audits, caplog.text)


async def test_lookup_keeps_a_contact_already_chosen(
    client: AsyncClient, store: Store
) -> None:
    first = await client.post(LOOKUP, headers=headers())
    chair = next(c for c in first.json()["found"] if c["job_title"].startswith("Chair"))
    store.opportunity["contact_id"] = UUID(chair["id"])
    again = await client.post(LOOKUP, headers=headers())
    assert again.json()["contact"]["id"] == chair["id"]
    assert len(store.contacts) == 2


async def test_nobody_holding_the_role(client: AsyncClient, store: Store) -> None:
    store.opportunity |= {
        "hiring_manager_role": "CTO",
        "hiring_manager_alternatives": [],
    }
    res = await client.post(LOOKUP, headers=headers())
    assert res.status_code == 200
    assert res.json() == {"contact": None, "found": []}
    assert store.events == [(OPP, "contact_not_found", {"roles": ["CTO"]})]


@pytest.mark.parametrize("category", ["do_not_contact", "restricted"])
async def test_blocked_companies_are_never_looked_up(
    client: AsyncClient, store: Store, category: str
) -> None:
    store.blocked = category
    res = await client.post(LOOKUP, headers=headers())
    assert res.status_code == 409
    assert store.provider_calls == 0 and store.contacts == {}


async def test_a_client_exclusion_does_not_block(
    client: AsyncClient, store: Store
) -> None:
    store.blocked = "client"
    assert (await client.post(LOOKUP, headers=headers())).status_code == 200


async def test_needs_a_hiring_manager_first(client: AsyncClient, store: Store) -> None:
    store.opportunity["hiring_manager_role"] = None
    res = await client.post(LOOKUP, headers=headers())
    assert res.status_code == 409 and "hiring manager" in res.json()["detail"]


async def test_a_real_domain_is_refused(client: AsyncClient, store: Store) -> None:
    store.domain = "acme.com"
    res = await client.post(LOOKUP, headers=headers())
    assert res.status_code == 422
    assert store.contacts == {}


@pytest.mark.parametrize("switch", ["not_demo", "setting_off"])
async def test_people_routes_do_not_exist_unless_allowed(
    client: AsyncClient, store: Store, monkeypatch: pytest.MonkeyPatch, switch: str
) -> None:
    if switch == "not_demo":
        store.is_demo = False
    else:
        monkeypatch.setattr(get_settings(), "people_features_enabled", False)
    calls = [
        client.post(LOOKUP, headers=headers()),
        client.put(
            f"/opportunities/{OPP}/contact",
            json={"contact_id": None},
            headers=headers(),
        ),
        client.get(f"/companies/{COMPANY}/contacts", headers=headers()),
        client.delete(f"/contacts/{uuid4()}", headers=headers()),
    ]
    for call in calls:
        assert (await call).status_code == 404
    assert store.provider_calls == 0


async def test_non_member_cannot_look_up(client: AsyncClient, store: Store) -> None:
    assert (await client.post(LOOKUP, headers=headers(OUTSIDER))).status_code == 403


async def test_choose_another_person_or_none(client: AsyncClient, store: Store) -> None:
    found = (await client.post(LOOKUP, headers=headers())).json()["found"]
    chair = found[1]
    url = f"/opportunities/{OPP}/contact"
    res = await client.put(url, json={"contact_id": chair["id"]}, headers=headers())
    assert res.status_code == 200
    assert res.json()["contact"]["id"] == chair["id"]
    assert store.events[-1][1:] == (
        "contact_chosen",
        {"contact_id": chair["id"], "job_title": "Chair of the Board"},
    )
    same = await client.put(url, json={"contact_id": chair["id"]}, headers=headers())
    assert same.status_code == 200 and len(store.events) == 2
    none = await client.put(url, json={"contact_id": None}, headers=headers())
    assert none.json()["contact"] is None and store.events[-1][1] == "contact_unlinked"
    assert no_names(store.events, store.audits)


async def test_cannot_choose_someone_at_another_company(
    client: AsyncClient, store: Store
) -> None:
    other = contact_row(
        OTHER_COMPANY,
        {"full_name": "X Y", "job_title": "CEO", "email": "x@other.example"},
    )
    store.contacts[other["id"]] = other
    res = await client.put(
        f"/opportunities/{OPP}/contact",
        json={"contact_id": str(other["id"])},
        headers=headers(),
    )
    assert res.status_code == 422


async def test_remove_erases_the_person(client: AsyncClient, store: Store) -> None:
    contact = (await client.post(LOOKUP, headers=headers())).json()["contact"]
    res = await client.delete(f"/contacts/{contact['id']}", headers=headers())
    assert res.status_code == 204
    assert UUID(contact["id"]) not in store.contacts
    assert store.opportunity["contact_id"] is None
    assert store.events[-1] == (
        OPP,
        "contact_removed",
        {"job_title": "Co-founder & CEO"},
    )
    assert store.audits[-1][:2] == ("contact", "delete")
    assert no_names(store.events, store.audits)
    gone = await client.delete(f"/contacts/{contact['id']}", headers=headers())
    assert gone.status_code == 404


async def test_list_company_contacts(client: AsyncClient, store: Store) -> None:
    await client.post(LOOKUP, headers=headers())
    res = await client.get(f"/companies/{COMPANY}/contacts", headers=headers())
    assert len(res.json()) == 2
    assert (
        await client.get(f"/companies/{uuid4()}/contacts", headers=headers())
    ).status_code == 404


@pytest.mark.parametrize(("allowed", "shown"), [(True, True), (False, False)])
async def test_opportunity_shows_its_contact_only_when_allowed(
    client: AsyncClient,
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
    allowed: bool,
    shown: bool,
) -> None:
    await client.post(LOOKUP, headers=headers())
    store.opportunity |= {
        "company_sector": None,
        "company_size_band": None,
        "company_funding_stage": None,
        "company_summary": None,
        "vacancy_status": "verified_live",
        "vacancy_url": None,
        "signal_id": None,
        "signal_kind": None,
        "signal_summary": None,
        "signal_published_at": None,
        "stage": "open",
        "hiring_manager_reason": None,
        "hiring_manager_confidence": None,
        "hiring_manager_source": "llm",
        "created_by": MEMBER,
        "created_at": NOW,
        "updated_at": NOW,
    }
    monkeypatch.setattr(get_settings(), "people_features_enabled", allowed)
    res = await client.get(f"/opportunities/{OPP}", headers=headers())
    assert res.status_code == 200, res.text
    contact = res.json()["contact"]
    assert (contact is not None) is shown
    if shown:
        assert contact["full_name"] == "Odile Marchetti"
    assert res.json()["contact_blocked"] is None
    # An exclusion added after someone was found: the card warns.
    store.blocked = "do_not_contact"
    res = await client.get(f"/opportunities/{OPP}", headers=headers())
    expected = "This company is on the do-not-contact list" if shown else None
    assert res.json()["contact_blocked"] == expected
