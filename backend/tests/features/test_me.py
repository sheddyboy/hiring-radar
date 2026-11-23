from uuid import uuid4

import pytest
from httpx import AsyncClient

from app import auth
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
