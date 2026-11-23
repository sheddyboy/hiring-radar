from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.projects import queries as project_queries
from app.features.signals import queries
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
MEMBER = uuid4()
PROJECT = uuid4()


def headers() -> dict:
    return {"Authorization": f"Bearer {make_token(MEMBER)}"}


def signal_row(**values: Any) -> dict[str, Any]:
    row = {
        "id": uuid4(),
        "company_id": uuid4(),
        "kind": "funding",
        "summary": "Raised a $40m Series B.",
        "published_at": datetime(2026, 10, 14, tzinfo=UTC),
        "source_url": "https://news.example.com/a",
        "created_at": datetime(2026, 11, 2, tzinfo=UTC),
        "company_name": "Northwind Pay",
        "company_status": "monitoring",
        "relevant_roles": 0,
    }
    return row | values


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    calls: list[dict] = []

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

    async def list_project_signals(
        conn, org_id, project_id, since, kind, without_roles, min_score, limit
    ):
        calls.append(
            {
                "org_id": org_id,
                "since": since,
                "kind": kind,
                "without_roles": without_roles,
                "min_score": min_score,
                "limit": limit,
            }
        )
        return [signal_row()]

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    monkeypatch.setattr(queries, "list_project_signals", list_project_signals)
    return calls


async def test_defaults_to_90_days_and_all_kinds(
    client: AsyncClient, seen: list[dict]
) -> None:
    res = await client.get(f"/projects/{PROJECT}/signals", headers=headers())
    assert res.status_code == 200, res.text
    [body] = res.json()
    assert body["company_name"] == "Northwind Pay"
    assert body["relevant_roles"] == 0
    [call] = seen
    assert call["org_id"] == ORG
    assert call["kind"] is None and call["without_roles"] is False
    assert call["min_score"] == 50 and call["limit"] == 500
    days = (datetime.now(UTC) - call["since"]).days
    assert 89 <= days <= 90


async def test_filters_pass_through(client: AsyncClient, seen: list[dict]) -> None:
    url = f"/projects/{PROJECT}/signals?days=30&kind=expansion&without_roles=true"
    assert (await client.get(url, headers=headers())).status_code == 200
    [call] = seen
    assert call["kind"] == "expansion" and call["without_roles"] is True
    assert 29 <= (datetime.now(UTC) - call["since"]).days <= 30


@pytest.mark.parametrize("query", ["days=7", "days=abc", "kind=gossip"])
async def test_bad_filters_are_422(
    client: AsyncClient, seen: list[dict], query: str
) -> None:
    res = await client.get(f"/projects/{PROJECT}/signals?{query}", headers=headers())
    assert res.status_code == 422
    assert seen == []


async def test_other_org_project_is_404(client: AsyncClient, seen: list[dict]) -> None:
    res = await client.get(f"/projects/{uuid4()}/signals", headers=headers())
    assert res.status_code == 404
    assert seen == []
