from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.companies import queries as company_queries
from app.features.research import queries
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
MEMBER = uuid4()
COMPANY = uuid4()


def headers() -> dict:
    return {"Authorization": f"Bearer {make_token(MEMBER)}"}


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []

    async def get_profile(conn, uid: UUID) -> dict:
        return {
            "id": uid,
            "org_id": ORG,
            "full_name": "Test User",
            "role": "consultant",
            "org_name": "Demo Search Partners",
        }

    async def get_company(conn, org_id, company_id):
        ours = (org_id, company_id) == (ORG, COMPANY)
        return {"id": company_id} if ours else None

    async def list_company_research(conn, org_id, company_id):
        calls.append((org_id, company_id))
        return [
            {
                "id": uuid4(),
                "company_id": company_id,
                "project_id": None,
                "run_id": None,
                "effort": "medium",
                "summary": "Acme Pay builds payment APIs.",
                "notes": {"overview": "Acme Pay builds payment APIs."},
                "sources": [
                    {"url": "https://acmepay.co.uk/news", "title": None, "field": "x"}
                ],
                "cost_dollars": 0.1,
                "cost_source": "exa",
                "created_at": datetime(2026, 11, 22, tzinfo=UTC),
            }
        ]

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(company_queries, "get_company", get_company)
    monkeypatch.setattr(queries, "list_company_research", list_company_research)
    return calls


async def test_lists_notes_for_the_org(client: AsyncClient, seen: list) -> None:
    res = await client.get(f"/companies/{COMPANY}/research", headers=headers())
    assert res.status_code == 200, res.text
    [note] = res.json()
    assert note["summary"] == "Acme Pay builds payment APIs."
    # Missing lists come back empty, so the page needs no null checks.
    assert note["notes"]["funding"] == [] and note["notes"]["bd_angle"] == ""
    assert note["sources"][0]["url"] == "https://acmepay.co.uk/news"
    assert seen == [(ORG, COMPANY)]


async def test_other_orgs_company_is_404(client: AsyncClient, seen: list) -> None:
    res = await client.get(f"/companies/{uuid4()}/research", headers=headers())
    assert res.status_code == 404
    assert seen == []
