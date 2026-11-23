from pathlib import Path
from uuid import UUID

import pytest
from httpx import AsyncClient

from app.features.companies.imports import MAX_ROWS, parse_company_csv
from tests.conftest import FIXTURES
from tests.features.companies.conftest import ORG, Store, add_project, add_user

pytestmark = pytest.mark.usefixtures("no_db")

CSV = Path(FIXTURES / "companies.csv").read_text()


def test_parses_rows_and_reports_bad_ones() -> None:
    companies, skipped = parse_company_csv(CSV)
    assert [(row, c.name, c.domain) for row, c in companies] == [
        (2, "Acme Ltd", "acme.co.uk"),
        (3, "Globex", "globex.com"),
        (8, "Vandelay, Industries", "vandelay.com"),
    ]
    acme = companies[0][1]
    assert acme.careers_url == "https://acme.co.uk/careers"
    # Columns the app doesn't know, like "Owner notes", are ignored.
    assert "notes" not in acme.model_dump_json()
    assert [(s.row, s.value) for s in skipped] == [
        (4, "Initech"),
        (5, "Hooli"),
        (6, "Acme Group"),
    ]
    assert skipped[1].reason == "domain: Not a valid domain"
    assert skipped[2].reason == "Repeats acme.co.uk from an earlier row"


@pytest.mark.parametrize("text", ["", "company,url\nAcme,acme.com", "domain\nacme.com"])
def test_header_needs_name_and_domain(text: str) -> None:
    with pytest.raises(ValueError, match="name column"):
        parse_company_csv(text)


def test_byte_order_mark_is_ignored() -> None:
    companies, _ = parse_company_csv("﻿name,domain\nAcme,acme.com\n")
    assert companies[0][1].domain == "acme.com"


def test_row_limit() -> None:
    rows = "".join(f"Co {i},co{i}.com\n" for i in range(MAX_ROWS + 1))
    with pytest.raises(ValueError, match="At most"):
        parse_company_csv("name,domain\n" + rows)


async def upload(
    client: AsyncClient, headers: dict, pid: UUID, csv: str = CSV, **extra: str
):
    body = {"csv": csv, **extra}
    return await client.post(
        f"/projects/{pid}/companies/import", json=body, headers=headers
    )


async def test_import_adds_with_status_and_audits(
    client: AsyncClient, store: Store
) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    response = await upload(client, headers, pid, status="monitoring")
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["added"], body["already_in_project"], body["excluded"]) == (3, 0, 0)
    assert [s["row"] for s in body["skipped"]] == [4, 5, 6]
    links = list(store.links.values())
    assert {(link["status"], link["added_by"]) for link in links} == {
        ("monitoring", "user")
    }
    assert {link["approved_by"] for link in links} == {uid}
    assert len(store.audit) == 3
    assert all(a["after"]["bulk"] for a in store.audit)
    assert all(a["after"]["status"] == "monitoring" for a in store.audit)


async def test_import_queues_enrichment_for_added_companies(
    client: AsyncClient, store: Store
) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    body = (await upload(client, headers, pid)).json()

    assert body["enrich_queued"] is True
    ((kind, payload),) = store.runs
    assert kind == "enrich"
    assert len(payload["company_ids"]) == body["added"] == 3


async def test_no_enrichment_when_nothing_was_added_or_one_is_active(
    client: AsyncClient, store: Store
) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    store.active_runs.add("enrich")
    body = (await upload(client, headers, pid)).json()
    assert body["added"] == 3 and body["enrich_queued"] is False
    store.active_runs.clear()
    again = (await upload(client, headers, pid)).json()
    assert again["added"] == 0 and again["enrich_queued"] is False
    assert store.runs == []


async def test_new_status_is_not_approved(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    await upload(client, headers, pid, csv="name,domain\nAcme,acme.com")
    (link,) = store.links.values()
    assert (link["status"], link["approved_by"]) == ("new", None)


async def test_reimport_keeps_status(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    await upload(client, headers, pid, status="priority")
    again = (await upload(client, headers, pid)).json()
    assert (again["added"], again["already_in_project"]) == (0, 3)
    assert {link["status"] for link in store.links.values()} == {"priority"}
    reasons = {s["row"]: s["reason"] for s in again["skipped"]}
    assert reasons[2] == "Already in project"


async def test_excluded_rows_are_skipped(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    store.excluded.add((ORG, "globex.com"))
    body = (await upload(client, headers, pid)).json()
    assert (body["added"], body["excluded"]) == (2, 1)
    assert {"row": 3, "value": "Globex", "reason": "On the exclusion list"} in body[
        "skipped"
    ]


async def test_alias_rows_resolve_to_one_company(
    client: AsyncClient, store: Store
) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    csv = "name,domain\nAcme,acme.com\nAcmePay,acmepay.com\nAcme brand,acme.io"
    await upload(client, headers, pid, csv="name,domain\nAcme,acme.com")
    (cid,) = store.companies
    store.aliases[(ORG, "acmepay.com")] = {
        "company_id": cid,
        "alias_domain": "acmepay.com",
        "kind": "brand",
    }
    body = (await upload(client, headers, pid, csv=csv)).json()
    assert (body["added"], body["already_in_project"]) == (1, 2)
    assert {s["row"] for s in body["skipped"]} == {2, 3}
    # An alias of an excluded company is excluded too.
    store.excluded.add((ORG, "acme.com"))
    pid2 = add_project(store, uid)
    body = (await upload(client, headers, pid2, csv=csv)).json()
    assert (body["added"], body["excluded"]) == (1, 2)


async def test_main_and_alias_rows_in_one_file_are_one_company(
    client: AsyncClient, store: Store
) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    await upload(
        client, headers, add_project(store, uid), csv="name,domain\nA,acme.com"
    )
    (cid,) = store.companies
    store.aliases[(ORG, "acmepay.com")] = {
        "company_id": cid,
        "alias_domain": "acmepay.com",
        "kind": "brand",
    }
    csv = "name,domain\nAcme,acme.com\nAcmePay,acmepay.com"
    body = (await upload(client, headers, pid, csv=csv)).json()
    assert body["added"] == 1
    assert body["skipped"] == [
        {"row": 3, "value": "AcmePay", "reason": "Same company as row 2"}
    ]


async def test_bad_file_and_status_rejected(client: AsyncClient, store: Store) -> None:
    uid, headers = add_user(store)
    pid = add_project(store, uid)
    assert (await upload(client, headers, pid, csv="a,b\n1,2")).status_code == 422
    bad = await upload(client, headers, pid, status="excluded")
    assert bad.status_code == 422
    assert store.links == {}


async def test_non_member_cannot_import(client: AsyncClient, store: Store) -> None:
    owner, _ = add_user(store)
    pid = add_project(store, owner)
    _, outsider = add_user(store)
    response = await upload(client, outsider, pid)
    assert response.status_code == 403
    assert store.links == {}
