from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.companies import queries as company_queries
from app.features.projects import queries as project_queries
from app.features.signals import queries as signal_queries
from app.features.vacancies import queries, routes
from tests.features.vacancies.test_routes import ORG, vacancy
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

MEMBER = uuid4()
OUTSIDER = uuid4()
PROJECT = uuid4()
VACANCY = uuid4()


def headers(uid: UUID) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


class Store:
    def __init__(self) -> None:
        self.row = {
            **vacancy("verified_live"),
            "id": VACANCY,
            "company_name": "Acme",
            "project_id": PROJECT,
            "relevance_score": 82,
            "score_reasons": [{"reason": "CFO in London", "evidence_url": "u"}],
            "own_role": False,
            "review_status": "new",
            "scored_at": datetime.now(UTC),
        }
        self.listed: list[tuple] = []
        self.audit: list[dict] = []
        self.events: list[dict] = []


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

    async def get_project(conn, org_id: UUID, project_id: UUID) -> dict | None:
        return {"id": project_id} if (org_id, project_id) == (ORG, PROJECT) else None

    async def list_members(conn, org_id: UUID, project_id: UUID) -> list[dict]:
        return [{"profile_id": MEMBER, "role": "owner"}]

    async def list_project_vacancies(conn, org_id, project_id, min_score, *filters):
        s.listed.append((org_id, project_id, min_score, *filters))
        return [s.row]

    async def get_project_vacancy(conn, org_id, project_id, vacancy_id):
        return dict(s.row) if vacancy_id == VACANCY else None

    async def update_project_vacancy(conn, org_id, project_id, vacancy_id, values):
        s.row.update(values)

    async def add_vacancy_events(conn, org_id, events) -> None:
        s.events += events

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audit.append({"actor_id": actor_id, "entity": entity, **kw})

    async def recent_signals(conn, org_id, company_ids) -> dict:
        assert org_id == ORG
        return {
            company_id: [
                {
                    "id": uuid4(),
                    "company_id": company_id,
                    "kind": "funding",
                    "summary": "Raised a $40m Series B.",
                    "published_at": datetime(2026, 10, 14, tzinfo=UTC),
                    "source_url": "https://news.example.com/a",
                    "created_at": datetime(2026, 11, 2, tzinfo=UTC),
                }
            ]
            for company_id in company_ids
        }

    monkeypatch.setattr(signal_queries, "recent_signals", recent_signals)
    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    for fn in (
        list_project_vacancies,
        get_project_vacancy,
        update_project_vacancy,
        add_vacancy_events,
    ):
        monkeypatch.setattr(queries, fn.__name__, fn)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    return s


async def test_list_defaults_to_open_and_min_score(
    client: AsyncClient, store: Store
) -> None:
    res = await client.get(f"/projects/{PROJECT}/vacancies", headers=headers(MEMBER))
    assert res.status_code == 200
    body = res.json()[0]
    assert body["company_name"] == "Acme"
    assert body["score_reasons"][0]["reason"] == "CFO in London"
    assert store.listed == [(ORG, PROJECT, 50, "open", None, "all")]


async def test_list_filters(client: AsyncClient, store: Store) -> None:
    url = (
        f"/projects/{PROJECT}/vacancies?min_score=0&status=closed&review_status=new"
        "&source=search"
    )
    assert (await client.get(url, headers=headers(MEMBER))).status_code == 200
    assert store.listed == [(ORG, PROJECT, 0, "closed", "new", "search")]
    bad = f"/projects/{PROJECT}/vacancies?source=linkedin"
    assert (await client.get(bad, headers=headers(MEMBER))).status_code == 422


async def test_other_org_project_is_404(client: AsyncClient, store: Store) -> None:
    res = await client.get(f"/projects/{uuid4()}/vacancies", headers=headers(MEMBER))
    assert res.status_code == 404


async def test_patch_audits_and_writes_edited_event(
    client: AsyncClient, store: Store
) -> None:
    res = await client.patch(
        f"/projects/{PROJECT}/vacancies/{VACANCY}",
        json={"review_status": "reviewed", "own_role": True},
        headers=headers(MEMBER),
    )
    assert res.status_code == 200
    assert res.json()["review_status"] == "reviewed"
    assert res.json()["own_role"] is True
    audit = store.audit[0]
    assert audit["entity"] == "project_vacancy"
    assert audit["before"]["review_status"] == "new"
    assert audit["after"]["own_role"] is True
    event = store.events[0]
    assert event["kind"] == "edited"
    assert event["actor_id"] == MEMBER


async def test_patch_without_change_writes_nothing(
    client: AsyncClient, store: Store
) -> None:
    res = await client.patch(
        f"/projects/{PROJECT}/vacancies/{VACANCY}",
        json={"review_status": "new"},
        headers=headers(MEMBER),
    )
    assert res.status_code == 200
    assert store.audit == [] and store.events == []


async def test_patch_needs_membership_and_a_field(
    client: AsyncClient, store: Store
) -> None:
    url = f"/projects/{PROJECT}/vacancies/{VACANCY}"
    body = {"review_status": "dismissed"}
    res = await client.patch(url, json=body, headers=headers(OUTSIDER))
    assert res.status_code == 403
    assert (
        await client.patch(url, json={}, headers=headers(MEMBER))
    ).status_code == 422
    missing = f"/projects/{PROJECT}/vacancies/{uuid4()}"
    res = await client.patch(missing, json=body, headers=headers(MEMBER))
    assert res.status_code == 404


@pytest.fixture
def summary(monkeypatch: pytest.MonkeyPatch, store: Store) -> list:
    seen: list = []

    async def count_project_vacancies(conn, org_id, project_id, min_score) -> dict:
        seen.append((org_id, project_id, min_score))
        return {"shown": 2, "ruled_out": 9, "below_threshold": 5}

    async def list_scoring_candidates(conn, org_id, project_id) -> list[dict]:
        # One changed role already scored, two never scored.
        now = datetime.now(UTC)
        return [{"scored_at": now}, {"scored_at": None}, {"scored_at": None}]

    monkeypatch.setattr(queries, "count_project_vacancies", count_project_vacancies)
    monkeypatch.setattr(queries, "list_scoring_candidates", list_scoring_candidates)
    return seen


async def test_summary_counts_hidden_and_awaiting_roles(
    client: AsyncClient, summary: list
) -> None:
    res = await client.get(
        f"/projects/{PROJECT}/vacancies/summary", headers=headers(MEMBER)
    )
    assert res.status_code == 200
    assert res.json() == {
        "shown": 2,
        "ruled_out": 9,
        "below_threshold": 5,
        "awaiting_score": 2,
        "min_score": 50,
    }
    assert summary == [(ORG, PROJECT, 50)]


async def test_summary_for_other_org_project_is_404(
    client: AsyncClient, summary: list
) -> None:
    res = await client.get(
        f"/projects/{uuid4()}/vacancies/summary", headers=headers(MEMBER)
    )
    assert res.status_code == 404
    assert summary == []


COMPANY = uuid4()


@pytest.fixture
def company_roles(monkeypatch: pytest.MonkeyPatch, store: Store) -> list:
    seen: list = []

    async def get_company(conn, org_id: UUID, company_id: UUID) -> dict | None:
        return {"id": company_id} if org_id == ORG else None

    async def list_company_vacancies_for_project(
        conn, org_id, company_id, project_id, status=None
    ) -> list[dict]:
        seen.append((org_id, company_id, project_id, status))
        reasons = [{"reason": "Below the bar", "evidence_url": "u"}]
        return [
            {**vacancy("verified_live"), "relevance_score": 82, "score_reasons": []},
            {
                **vacancy("verified_live"),
                "relevance_score": 20,
                "score_reasons": reasons,
            },
            {**vacancy("verified_live"), "relevance_score": None, "score_reasons": []},
            # A search role repeating another: the project list hides it.
            {
                **vacancy("unverified"),
                "source": "search",
                "relevance_score": 76,
                "score_reasons": [],
                "duplicate_of": uuid4(),
            },
        ]

    monkeypatch.setattr(company_queries, "get_company", get_company)
    monkeypatch.setattr(
        queries,
        "list_company_vacancies_for_project",
        list_company_vacancies_for_project,
    )
    return seen


async def test_company_roles_carry_project_scores(
    client: AsyncClient, company_roles: list
) -> None:
    res = await client.get(
        f"/companies/{COMPANY}/vacancies?status=verified_live&project_id={PROJECT}",
        headers=headers(MEMBER),
    )
    assert res.status_code == 200
    body = res.json()
    assert [(r["relevance_score"], r["shown_in_project"]) for r in body] == [
        (82, True),
        (20, False),
        (None, False),
        (76, False),
    ]
    assert body[1]["score_reasons"][0]["reason"] == "Below the bar"
    assert company_roles == [(ORG, COMPANY, PROJECT, "verified_live")]


async def test_company_roles_for_other_org_project_is_404(
    client: AsyncClient, company_roles: list
) -> None:
    res = await client.get(
        f"/companies/{COMPANY}/vacancies?project_id={uuid4()}",
        headers=headers(MEMBER),
    )
    assert res.status_code == 404
    assert company_roles == []
