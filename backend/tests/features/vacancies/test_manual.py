from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.features.companies import queries as company_queries
from app.features.projects import queries as project_queries
from app.features.vacancies import manual, queries
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
MEMBER = uuid4()
VIEWER = uuid4()
PROJECT = uuid4()
COMPANY = uuid4()
URL = "https://acme.example.com/jobs/cfo"


def headers(uid: UUID) -> dict:
    return {"Authorization": f"Bearer {make_token(uid)}"}


class Store:
    def __init__(self) -> None:
        self.inserted: list[dict] = []
        self.scores: list[dict] = []
        self.events: list[dict] = []
        self.audits: list[dict] = []
        self.existing: dict | None = None


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    s = Store()
    vacancy_id = uuid4()

    async def get_profile(conn, uid: UUID) -> dict:
        role = "consultant"
        return {
            "id": uid,
            "org_id": ORG,
            "full_name": "Jane Doe",
            "role": role,
            "org_name": "Demo Search Partners",
        }

    async def get_project(conn, org_id, project_id) -> dict | None:
        return {"id": project_id} if (org_id, project_id) == (ORG, PROJECT) else None

    async def list_members(conn, org_id, project_id) -> list[dict]:
        return [{"profile_id": MEMBER, "role": "owner"}]

    async def get_project_company(conn, org_id, project_id, company_id):
        return {"id": COMPANY, "name": "Acme"} if company_id == COMPANY else None

    async def find_vacancy_by_url(conn, org_id, company_id, url):
        return s.existing

    async def insert_vacancy(conn, org_id, values) -> UUID:
        s.inserted.append(values)
        return vacancy_id

    async def upsert_project_vacancies(conn, org_id, project_id, rows) -> None:
        s.scores += rows

    async def add_vacancy_events(conn, org_id, events) -> None:
        s.events += events

    async def get_project_vacancy(conn, org_id, project_id, vid):
        now = datetime.now(UTC)
        values = s.inserted[0]
        return {
            **values,
            "id": vid,
            "org_id": ORG,
            "description_extract": None,
            "posted_at": None,
            "first_seen_at": now,
            "last_verified_at": None,
            "changed_at": now,
            "is_agency_ad": False,
            "duplicate_of": None,
            "corrections": {},
            "created_at": now,
            "updated_at": now,
            "company_name": "Acme",
            "project_id": project_id,
            "relevance_score": s.scores[0]["relevance_score"],
            "score_reasons": s.scores[0]["score_reasons"],
            "own_role": False,
            "review_status": "new",
            "scored_at": now,
        }

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audits.append({"entity": entity, "action": action, **kw})

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    monkeypatch.setattr(company_queries, "get_project_company", get_project_company)
    for fn in (
        find_vacancy_by_url,
        insert_vacancy,
        upsert_project_vacancies,
        add_vacancy_events,
        get_project_vacancy,
    ):
        monkeypatch.setattr(queries, fn.__name__, fn)
    monkeypatch.setattr(manual, "write_audit", write_audit)
    return s


def body(**extra) -> dict:
    return {
        "company_id": str(COMPANY),
        "title": " Chief  Financial Officer ",
        "url": URL,
        **extra,
    }


async def test_adds_possibly_live_role(client: AsyncClient, store: Store) -> None:
    res = await client.post(
        f"/projects/{PROJECT}/vacancies", json=body(), headers=headers(MEMBER)
    )
    assert res.status_code == 201
    out = res.json()
    assert out["status"] == "possibly_live"
    assert out["source"] == "manual"
    assert out["title"] == "Chief Financial Officer"
    assert out["seniority"] == "executive"
    assert out["relevance_score"] == 100
    assert out["score_reasons"] == [
        {"reason": "Added by hand by Jane Doe", "evidence_url": URL}
    ]
    assert store.events[0]["kind"] == "first_seen"
    assert store.events[0]["actor_id"] == MEMBER
    assert store.audits[0]["action"] == "create"
    assert store.audits[0]["after"]["project_id"] == PROJECT


async def test_note_and_score_used(client: AsyncClient, store: Store) -> None:
    res = await client.post(
        f"/projects/{PROJECT}/vacancies",
        json=body(relevance_score=70, note="Heard from a contact"),
        headers=headers(MEMBER),
    )
    assert res.json()["relevance_score"] == 70
    assert res.json()["score_reasons"][0]["reason"] == "Heard from a contact"


async def test_duplicate_url_is_409(client: AsyncClient, store: Store) -> None:
    store.existing = {"title": "CFO"}
    res = await client.post(
        f"/projects/{PROJECT}/vacancies", json=body(), headers=headers(MEMBER)
    )
    assert res.status_code == 409
    assert store.inserted == []


async def test_company_not_in_project_is_404(client: AsyncClient, store: Store) -> None:
    res = await client.post(
        f"/projects/{PROJECT}/vacancies",
        json=body(company_id=str(uuid4())),
        headers=headers(MEMBER),
    )
    assert res.status_code == 404


async def test_non_member_cannot_add(client: AsyncClient, store: Store) -> None:
    res = await client.post(
        f"/projects/{PROJECT}/vacancies", json=body(), headers=headers(VIEWER)
    )
    assert res.status_code == 403
    assert store.inserted == []


@pytest.mark.parametrize(
    "extra",
    [
        {"url": "javascript:alert(1)"},
        {"url": "acme.com/jobs"},
        {"title": "  "},
        {"relevance_score": 101},
        {"status": "verified_live", "title": ""},
    ],
)
async def test_bad_input_rejected(
    client: AsyncClient, store: Store, extra: dict
) -> None:
    res = await client.post(
        f"/projects/{PROJECT}/vacancies", json=body(**extra), headers=headers(MEMBER)
    )
    assert res.status_code == 422
