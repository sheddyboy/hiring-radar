from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from tests.features.companies.conftest import (
    OTHER_ORG,
    Store,
    add_project,
    add_user,
)

pytestmark = pytest.mark.usefixtures("no_db")


async def new_company(
    client: AsyncClient, headers: dict, pid: UUID, domain: str, name: str
) -> str:
    body = {"name": name, "domain": domain}
    url = f"/projects/{pid}/companies"
    response = await client.post(url, json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def alias(
    client: AsyncClient, headers: dict, cid: str, domain: str, kind: str = "brand"
):
    body = {"alias_domain": domain, "kind": kind}
    return await client.post(f"/companies/{cid}/aliases", json=body, headers=headers)


@pytest.fixture
async def acme(client: AsyncClient, store: Store) -> tuple[dict, UUID, str]:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    cid = await new_company(client, headers, pid, "acme.com", "Acme")
    return headers, pid, cid


async def test_add_alias_resolves_and_audits(
    client: AsyncClient, store: Store, acme: tuple
) -> None:
    headers, pid, cid = acme
    response = await alias(client, headers, cid, "https://www.AcmePay.co.uk/")
    assert response.status_code == 201, response.text
    assert response.json() == [{"alias_domain": "acmepay.co.uk", "kind": "brand"}]
    assert store.audit[-1] == {
        "entity": "company",
        "action": "add_alias",
        "after": {"alias_domain": "acmepay.co.uk", "kind": "brand"},
    }
    # The brand domain now lands on Acme, which is already in the project.
    body = {"name": "AcmePay", "domain": "acmepay.co.uk"}
    again = await client.post(f"/projects/{pid}/companies", json=body, headers=headers)
    assert again.status_code == 409
    assert len(store.companies) == 1
    detail = await client.get(f"/companies/{cid}", headers=headers)
    assert detail.json()["aliases"] == [
        {"alias_domain": "acmepay.co.uk", "kind": "brand"}
    ]


async def test_own_domain_rejected(client: AsyncClient, acme: tuple) -> None:
    headers, _, cid = acme
    assert (await alias(client, headers, cid, "careers.acme.com")).status_code == 422


@pytest.mark.parametrize(("domain", "kind"), [("acme", "brand"), ("x.com", "redirect")])
async def test_bad_alias_rejected(
    client: AsyncClient, acme: tuple, domain: str, kind: str
) -> None:
    headers, _, cid = acme
    assert (await alias(client, headers, cid, domain, kind)).status_code == 422


async def test_other_company_domain_or_alias_conflicts(
    client: AsyncClient, store: Store, acme: tuple
) -> None:
    headers, pid, cid = acme
    globex = await new_company(client, headers, pid, "globex.com", "Globex")
    taken = await alias(client, headers, cid, "globex.com")
    assert taken.status_code == 409
    assert taken.json()["detail"] == "globex.com already belongs to Globex"
    assert (await alias(client, headers, globex, "gx.io")).status_code == 201
    assert (await alias(client, headers, cid, "gx.io")).status_code == 409
    assert (await alias(client, headers, globex, "gx.io")).status_code == 409
    assert len(store.aliases) == 1


async def test_remove_alias_audits(
    client: AsyncClient, store: Store, acme: tuple
) -> None:
    headers, _, cid = acme
    await alias(client, headers, cid, "acmepay.com", "subsidiary")
    response = await client.delete(
        f"/companies/{cid}/aliases/acmepay.com", headers=headers
    )
    assert response.status_code == 204
    assert store.aliases == {}
    assert store.audit[-1]["action"] == "remove_alias"
    assert store.audit[-1]["before"] == {
        "alias_domain": "acmepay.com",
        "kind": "subsidiary",
    }
    missing = await client.delete(
        f"/companies/{cid}/aliases/acmepay.com", headers=headers
    )
    assert missing.status_code == 404


async def test_other_org_cannot_touch_aliases(
    client: AsyncClient, store: Store, acme: tuple
) -> None:
    headers, _, cid = acme
    await alias(client, headers, cid, "acmepay.com")
    _, outsider = add_user(store, org_id=OTHER_ORG)
    assert (await alias(client, outsider, cid, "acme.io")).status_code == 404
    url = f"/companies/{cid}/aliases/acmepay.com"
    gone = await client.delete(url, headers=outsider)
    assert gone.status_code == 404
    assert (await alias(client, outsider, str(uuid4()), "acme.io")).status_code == 404
    assert len(store.aliases) == 1
