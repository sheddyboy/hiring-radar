from datetime import UTC, datetime
from typing import get_args
from uuid import UUID, uuid4

import pytest
from fastapi.encoders import jsonable_encoder
from httpx import AsyncClient

from app import auth
from app.features.vacancies import corrections, queries
from app.features.vacancies.corrections import apply_corrections
from app.features.vacancies.matching import LEVELS
from app.features.vacancies.schemas import Seniority
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")

ORG = uuid4()
USER = uuid4()
COMPANY = uuid4()
HEADERS = {"Authorization": f"Bearer {make_token(USER)}"}


def test_corrections_overlay_feed_values() -> None:
    row = {
        "title": "Finance Lead",
        "seniority": "senior",
        "closes_at": None,
        "corrections": {
            "title": "Chief Financial Officer",
            "seniority": "executive",
            "closes_at": "2026-12-01T00:00:00+00:00",
            "url": "https://not-correctable.example.com",
        },
    }
    shown = apply_corrections(row)
    assert shown["title"] == "Chief Financial Officer"
    assert shown["seniority"] == "executive"
    assert shown["closes_at"] == datetime(2026, 12, 1, tzinfo=UTC)
    assert shown["corrected_fields"] == ["closes_at", "seniority", "title"]
    assert "url" not in shown


def test_no_corrections_leaves_row_alone() -> None:
    shown = apply_corrections({"title": "CFO", "corrections": {}})
    assert shown["title"] == "CFO"
    assert shown["corrected_fields"] == []


def test_seniority_choices_match_matching_levels() -> None:
    assert get_args(Seniority) == LEVELS


def vacancy(source: str = "lever", **extra) -> dict:
    now = datetime.now(UTC)
    return {
        "id": uuid4(),
        "org_id": ORG,
        "company_id": COMPANY,
        "source": source,
        "source_job_id": "abc",
        "url": "https://jobs.lever.co/acme/abc",
        "title": "Finance Lead",
        "location": "London",
        "workplace_model": "hybrid",
        "employment_type": None,
        "seniority": "senior",
        "description_extract": None,
        "posted_at": None,
        "first_seen_at": now,
        "last_verified_at": now,
        "changed_at": now,
        "closes_at": None,
        "status": "verified_live",
        "is_agency_ad": False,
        "duplicate_of": None,
        "corrections": {},
        "created_at": now,
        "updated_at": now,
        **extra,
    }


class Store:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.rows: dict[UUID, dict] = {}
        self.audits: list[dict] = []
        self.events: list[dict] = []

        async def get_profile(conn, uid: UUID) -> dict:
            return {
                "id": uid,
                "org_id": ORG,
                "full_name": "Jane Doe",
                "role": "consultant",
                "org_name": "Demo Search Partners",
            }

        async def get_vacancy(conn, org_id, vacancy_id) -> dict | None:
            row = self.rows.get(vacancy_id)
            return dict(row) if row and org_id == ORG else None

        async def update_vacancy(conn, org_id, vacancy_id, fixes, status=None):
            row = self.rows[vacancy_id]
            row["corrections"] = jsonable_encoder(fixes)
            if status is not None:
                row["status"] = status

        async def add_vacancy_events(conn, org_id, events) -> None:
            self.events += events

        async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
            self.audits.append({"entity": entity, "action": action, **kw})

        monkeypatch.setattr(auth, "get_profile", get_profile)
        monkeypatch.setattr(queries, "get_vacancy", get_vacancy)
        monkeypatch.setattr(queries, "update_vacancy", update_vacancy)
        monkeypatch.setattr(queries, "add_vacancy_events", add_vacancy_events)
        monkeypatch.setattr(corrections, "write_audit", write_audit)

    def add(self, row: dict) -> dict:
        self.rows[row["id"]] = row
        return row


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    return Store(monkeypatch)


async def test_correct_title_is_audited(client: AsyncClient, store: Store) -> None:
    row = store.add(vacancy())
    res = await client.patch(
        f"/vacancies/{row['id']}",
        json={"title": "Chief Financial Officer", "seniority": "executive"},
        headers=HEADERS,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["title"] == "Chief Financial Officer"
    assert body["corrected_fields"] == ["seniority", "title"]
    # The feed value stays underneath for the next refresh to compare against.
    assert store.rows[row["id"]]["title"] == "Finance Lead"
    assert store.audits[0]["action"] == "correct"
    assert store.audits[0]["before"]["title"] == "Finance Lead"
    assert store.audits[0]["after"]["company_id"] == COMPANY
    assert store.audits[0]["after"]["vacancy_title"] == "Finance Lead"
    assert store.events[0]["kind"] == "edited"
    assert store.events[0]["actor_id"] == USER


async def test_feed_value_drops_correction(client: AsyncClient, store: Store) -> None:
    row = store.add(vacancy(corrections={"title": "CFO"}))
    res = await client.patch(
        f"/vacancies/{row['id']}", json={"title": "Finance Lead"}, headers=HEADERS
    )
    assert res.json()["corrected_fields"] == []
    assert store.rows[row["id"]]["corrections"] == {}


async def test_same_value_writes_nothing(client: AsyncClient, store: Store) -> None:
    row = store.add(vacancy(corrections={"title": "CFO"}))
    res = await client.patch(
        f"/vacancies/{row['id']}", json={"title": "CFO"}, headers=HEADERS
    )
    assert res.status_code == 200
    assert store.audits == [] and store.events == []


async def test_location_can_be_cleared(client: AsyncClient, store: Store) -> None:
    row = store.add(vacancy())
    res = await client.patch(
        f"/vacancies/{row['id']}", json={"location": None}, headers=HEADERS
    )
    assert res.json()["location"] is None
    assert res.json()["corrected_fields"] == ["location"]


async def test_reset_restores_feed(client: AsyncClient, store: Store) -> None:
    row = store.add(vacancy(corrections={"title": "CFO"}))
    res = await client.delete(f"/vacancies/{row['id']}/corrections", headers=HEADERS)
    assert res.json()["title"] == "Finance Lead"
    assert store.audits[0]["action"] == "reset_corrections"


async def test_status_only_for_manual(client: AsyncClient, store: Store) -> None:
    fed = store.add(vacancy())
    res = await client.patch(
        f"/vacancies/{fed['id']}", json={"status": "closed"}, headers=HEADERS
    )
    assert res.status_code == 422
    manual = store.add(vacancy(source="manual", status="possibly_live"))
    res = await client.patch(
        f"/vacancies/{manual['id']}", json={"status": "closed"}, headers=HEADERS
    )
    assert res.json()["status"] == "closed"


@pytest.mark.parametrize(
    "body",
    [{}, {"title": ""}, {"title": None}, {"status": "verified_live"}, {"url": "x"}],
)
async def test_bad_bodies_rejected(
    client: AsyncClient, store: Store, body: dict
) -> None:
    row = store.add(vacancy())
    res = await client.patch(f"/vacancies/{row['id']}", json=body, headers=HEADERS)
    assert res.status_code == 422


async def test_unknown_vacancy_is_404(client: AsyncClient, store: Store) -> None:
    res = await client.patch(
        f"/vacancies/{uuid4()}", json={"title": "CFO"}, headers=HEADERS
    )
    assert res.status_code == 404
