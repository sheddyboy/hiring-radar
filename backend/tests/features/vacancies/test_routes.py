from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.companies import queries as company_queries
from app.features.vacancies import queries
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
USER = uuid4()
COMPANY = uuid4()
HEADERS = {"Authorization": f"Bearer {make_token(USER)}"}


def vacancy(status: str) -> dict:
    now = datetime.now(UTC)
    return {
        "id": uuid4(),
        "org_id": ORG,
        "company_id": COMPANY,
        "source": "lever",
        "source_job_id": "abc",
        "url": "https://jobs.lever.co/acme/abc",
        "title": "Chief Financial Officer",
        "location": "London",
        "workplace_model": "hybrid",
        "employment_type": None,
        "seniority": None,
        "description_extract": None,
        "posted_at": None,
        "first_seen_at": now,
        "last_verified_at": now,
        "changed_at": now,
        "closes_at": None,
        "status": status,
        "is_agency_ad": False,
        "duplicate_of": None,
        "created_at": now,
        "updated_at": now,
    }


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list:
    seen: list = []

    async def get_profile(conn, uid: UUID) -> dict:
        return {
            "id": uid,
            "org_id": ORG,
            "full_name": "Test User",
            "role": "consultant",
            "org_name": "Demo Search Partners",
        }

    async def get_company(conn, org_id: UUID, company_id: UUID) -> dict | None:
        return {"id": company_id} if org_id == ORG and company_id == COMPANY else None

    async def list_company_vacancies(conn, org_id, company_id, status=None) -> list:
        seen.append((org_id, company_id, status))
        return [vacancy(status or "verified_live")]

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(company_queries, "get_company", get_company)
    monkeypatch.setattr(queries, "list_company_vacancies", list_company_vacancies)
    return seen


async def test_lists_company_vacancies(client: AsyncClient, calls: list) -> None:
    res = await client.get(
        f"/companies/{COMPANY}/vacancies?status=closed", headers=HEADERS
    )
    assert res.status_code == 200
    assert res.json()[0]["status"] == "closed"
    assert calls == [(ORG, COMPANY, "closed")]


async def test_company_outside_org_is_404(client: AsyncClient, calls: list) -> None:
    res = await client.get(f"/companies/{uuid4()}/vacancies", headers=HEADERS)
    assert res.status_code == 404
    assert calls == []


async def test_bad_status_rejected(client: AsyncClient, calls: list) -> None:
    res = await client.get(
        f"/companies/{COMPANY}/vacancies?status=open", headers=HEADERS
    )
    assert res.status_code == 422


async def test_company_vacancies_without_a_project_have_no_score(
    client: AsyncClient, calls: list
) -> None:
    res = await client.get(f"/companies/{COMPANY}/vacancies", headers=HEADERS)
    assert res.status_code == 200
    body = res.json()[0]
    assert body["relevance_score"] is None
    assert body["shown_in_project"] is None
