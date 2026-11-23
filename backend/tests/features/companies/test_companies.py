from typing import get_args
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app.features.companies.schemas import AtsProvider, CompanyRefreshFrequency
from app.features.schedules.rules import COMPANY_REFRESH_FREQUENCIES
from app.features.vacancies.sources import SOURCES
from tests.features.companies.conftest import (
    ORG,
    OTHER_ORG,
    Store,
    add_project,
    add_user,
)

pytestmark = pytest.mark.usefixtures("no_db")


async def add_company(
    client: AsyncClient, headers: dict, pid: UUID, domain: str, name: str = "Acme"
):
    body = {"name": name, "domain": domain, "sector": "Fintech"}
    return await client.post(f"/projects/{pid}/companies", json=body, headers=headers)


async def test_manual_add_and_variant_is_conflict(
    client: AsyncClient, store: Store
) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    first = await add_company(client, headers, pid, "https://www.acme.co.uk/about")
    assert first.status_code == 201, first.text
    body = first.json()
    assert (body["domain"], body["status"], body["added_by"]) == (
        "acme.co.uk",
        "new",
        "user",
    )
    again = await add_company(client, headers, pid, "careers.acme.co.uk")
    assert again.status_code == 409
    assert len(store.companies) == 1
    assert [a["action"] for a in store.audit] == ["add"]


async def test_same_company_reused_across_projects(
    client: AsyncClient, store: Store
) -> None:
    uid, headers = add_user(store)
    p1, p2 = add_project(store, uid), add_project(store, uid)
    assert (await add_company(client, headers, p1, "acme.com")).status_code == 201
    assert (await add_company(client, headers, p2, "acme.com")).status_code == 201
    assert len(store.companies) == 1
    assert len(store.links) == 2


async def test_excluded_company_rejected(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    store.excluded.add((ORG, "acme.com"))
    response = await add_company(client, headers, pid, "jobs.acme.com")
    assert response.status_code == 422
    assert store.companies == {}


async def test_invalid_domain_rejected(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    assert (await add_company(client, headers, pid, "co.uk")).status_code == 422


async def test_status_change_audited_and_approves(
    client: AsyncClient, store: Store
) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "acme.com")).json()["id"]
    response = await client.patch(
        f"/projects/{pid}/companies/{cid}", json={"status": "priority"}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["status"] == "priority"
    assert response.json()["approved_by"] == str(uid)
    assert store.audit[-1]["action"] == "update_status"
    assert store.audit[-1]["before"]["status"] == "new"
    assert store.audit[-1]["after"]["status"] == "priority"


async def test_bad_status_rejected(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "acme.com")).json()["id"]
    url = f"/projects/{pid}/companies/{cid}"
    assert (
        await client.patch(url, json={"status": "won"}, headers=headers)
    ).status_code == 422
    listed = await client.get(f"/projects/{pid}/companies?status=won", headers=headers)
    assert listed.status_code == 422


async def test_list_filters_by_status(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "acme.com")).json()["id"]
    await add_company(client, headers, pid, "globex.com", name="Globex")
    await client.patch(
        f"/projects/{pid}/companies/{cid}", json={"status": "archived"}, headers=headers
    )
    all_rows = (await client.get(f"/projects/{pid}/companies", headers=headers)).json()
    new_rows = (
        await client.get(f"/projects/{pid}/companies?status=new", headers=headers)
    ).json()
    assert len(all_rows) == 2
    assert [r["name"] for r in new_rows] == ["Globex"]


async def test_non_member_cannot_add(client: AsyncClient, store: Store) -> None:
    owner, _ = add_user(store)
    pid = add_project(store, owner)
    _, outsider = add_user(store)
    assert (await add_company(client, outsider, pid, "acme.com")).status_code == 403


async def test_other_org_gets_404(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "acme.com")).json()["id"]
    _, other = add_user(store, role="admin", org_id=OTHER_ORG)
    assert (
        await client.get(f"/projects/{pid}/companies", headers=other)
    ).status_code == 404
    assert (await client.get(f"/companies/{cid}", headers=other)).status_code == 404


async def test_company_detail(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "acme.com")).json()["id"]
    body = (await client.get(f"/companies/{cid}", headers=headers)).json()
    assert body["domain"] == "acme.com"
    assert body["aliases"] == [] and body["evidence"] == []


async def test_requires_auth(client: AsyncClient, store: Store) -> None:
    assert (await client.get(f"/companies/{uuid4()}")).status_code == 401


def test_manual_providers_match_sources() -> None:
    assert set(get_args(AtsProvider)) == set(SOURCES)


async def test_set_and_clear_ats(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "curve.com")).json()["id"]
    body = {"ats_provider": "ashby", "ats_board": "curve"}
    response = await client.patch(f"/companies/{cid}", json=body, headers=headers)
    assert response.status_code == 200, response.text
    assert (response.json()["ats_provider"], response.json()["ats_board"]) == (
        "ashby",
        "curve",
    )
    assert store.audit[-1]["action"] == "update_ats"
    assert store.audit[-1]["before"] == {"ats_provider": None, "ats_board": None}
    assert store.audit[-1]["after"] == body
    # The same value again is a no-op with no audit row.
    await client.patch(f"/companies/{cid}", json=body, headers=headers)
    assert [a["action"] for a in store.audit].count("update_ats") == 1
    cleared = await client.patch(
        f"/companies/{cid}",
        json={"ats_provider": None, "ats_board": None},
        headers=headers,
    )
    assert cleared.json()["ats_provider"] is None
    assert store.audit[-1]["before"] == body


@pytest.mark.parametrize(
    "body",
    [
        {"ats_provider": "workday", "ats_board": "curve"},
        {"ats_provider": "lever", "ats_board": "https://jobs.lever.co/curve"},
        {"ats_provider": "lever", "ats_board": None},
        {"ats_provider": None, "ats_board": "curve"},
    ],
)
async def test_bad_ats_rejected(client: AsyncClient, store: Store, body: dict) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "curve.com")).json()["id"]
    response = await client.patch(f"/companies/{cid}", json=body, headers=headers)
    assert response.status_code == 422
    assert store.companies[UUID(cid)]["ats_provider"] is None


async def test_other_org_cannot_set_ats(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "curve.com")).json()["id"]
    _, other = add_user(store, role="admin", org_id=OTHER_ORG)
    body = {"ats_provider": "ashby", "ats_board": "curve"}
    response = await client.patch(f"/companies/{cid}", json=body, headers=other)
    assert response.status_code == 404
    assert store.companies[UUID(cid)]["ats_provider"] is None


async def test_company_refresh_schedule(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "sokin.com")).json()["id"]
    detail = (await client.get(f"/companies/{cid}", headers=headers)).json()
    assert detail["refresh_frequency"] == "default"
    assert (detail["refresh_state"], detail["next_refresh_at"]) == (
        "follows_projects",
        None,
    )

    url = f"/companies/{cid}/refresh-schedule"
    response = await client.patch(
        url, json={"refresh_frequency": "every_2_hours"}, headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["refresh_frequency"] == "every_2_hours"
    assert store.audit[-1]["action"] == "update_refresh_frequency"
    assert store.audit[-1]["before"] == {"refresh_frequency": "default"}
    assert store.audit[-1]["after"] == {"refresh_frequency": "every_2_hours"}
    # The same value again is a no-op with no audit row.
    await client.patch(
        url, json={"refresh_frequency": "every_2_hours"}, headers=headers
    )
    actions = [a["action"] for a in store.audit]
    assert actions.count("update_refresh_frequency") == 1

    # Still "new" in its project, so no active project monitors it yet.
    detail = (await client.get(f"/companies/{cid}", headers=headers)).json()
    assert detail["refresh_state"] == "not_monitored"
    await client.patch(
        f"/projects/{pid}/companies/{cid}",
        json={"status": "monitoring"},
        headers=headers,
    )
    detail = (await client.get(f"/companies/{cid}", headers=headers)).json()
    assert detail["refresh_state"] == "due"


@pytest.mark.parametrize("frequency", ["weekly", "manual", "every_hour", None])
async def test_bad_refresh_frequency_rejected(
    client: AsyncClient, store: Store, frequency: str | None
) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "sokin.com")).json()["id"]
    response = await client.patch(
        f"/companies/{cid}/refresh-schedule",
        json={"refresh_frequency": frequency},
        headers=headers,
    )
    assert response.status_code == 422


async def test_other_org_cannot_set_refresh_schedule(
    client: AsyncClient, store: Store
) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = (await add_company(client, headers, pid, "sokin.com")).json()["id"]
    _, other = add_user(store, role="admin", org_id=OTHER_ORG)
    response = await client.patch(
        f"/companies/{cid}/refresh-schedule",
        json={"refresh_frequency": "daily"},
        headers=other,
    )
    assert response.status_code == 404


def test_company_frequencies_match_the_rules() -> None:
    choices = set(get_args(CompanyRefreshFrequency))
    assert choices == {"default", *COMPANY_REFRESH_FREQUENCIES}
