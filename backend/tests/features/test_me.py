from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app import auth
from app.config import get_settings
from tests.tokens import make_token

pytestmark = pytest.mark.usefixtures("no_db")


async def test_me_returns_user_and_org(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, org_id = uuid4(), uuid4()
    profile = {
        "id": user_id,
        "org_id": org_id,
        "full_name": "Test Consultant",
        "role": "consultant",
        "org_name": "Demo Search Partners",
    }

    async def fake_get_profile(conn: object, uid: object) -> dict | None:
        return profile if uid == user_id else None

    monkeypatch.setattr(auth, "get_profile", fake_get_profile)
    response = await client.get(
        "/me", headers={"Authorization": f"Bearer {make_token(user_id)}"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == str(user_id)
    assert body["org_id"] == str(org_id)
    assert body["org_name"] == "Demo Search Partners"
    assert body["role"] == "consultant"
    assert body["demo_mode"] is False
    assert body["demo_live_llm"] is False
    assert body["people_features"] is False


async def test_me_without_profile_is_forbidden(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def no_profile(conn: object, uid: object) -> None:
        return None

    monkeypatch.setattr(auth, "get_profile", no_profile)
    response = await client.get(
        "/me", headers={"Authorization": f"Bearer {make_token(uuid4())}"}
    )
    assert response.status_code == 403


async def test_me_without_token_is_unauthorised(client: AsyncClient) -> None:
    response = await client.get("/me")
    assert response.status_code == 401


async def test_me_with_bad_token_is_unauthorised(client: AsyncClient) -> None:
    response = await client.get("/me", headers={"Authorization": "Bearer nope"})
    assert response.status_code == 401


async def test_me_says_when_demo_ai_steps_run_live(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "demo_mode", "replay")
    monkeypatch.setattr(settings, "demo_live_llm", True)
    user_id = uuid4()

    async def fake_get_profile(conn: object, uid: UUID) -> dict:
        return {
            "id": uid,
            "org_id": uuid4(),
            "full_name": "Demo Consultant",
            "role": "admin",
            "org_name": "Demo Search Partners",
        }

    monkeypatch.setattr(auth, "get_profile", fake_get_profile)
    response = await client.get(
        "/me", headers={"Authorization": f"Bearer {make_token(user_id)}"}
    )
    body = response.json()
    assert body["demo_mode"] is True and body["demo_live_llm"] is True
