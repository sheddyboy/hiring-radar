from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy.dialects import postgresql

from app import auth
from app.auth import CurrentUser
from app.config import get_settings
from app.features.accounts import queries as account_queries
from app.features.contacts.access import people_allowed, require_people
from tests.tokens import make_token


def user(is_demo: bool) -> CurrentUser:
    return CurrentUser(
        user_id=uuid4(),
        email=None,
        full_name="Demo Consultant",
        role="consultant",
        org_id=uuid4(),
        org_name="Demo Search Partners",
        org_is_demo=is_demo,
    )


def test_off_by_default_even_for_a_demo_org() -> None:
    assert get_settings().people_features_enabled is False
    assert not people_allowed(user(is_demo=True))


@pytest.mark.parametrize(
    ("enabled", "is_demo", "allowed"),
    [
        (False, False, False),
        (False, True, False),
        (True, False, False),
        (True, True, True),
    ],
)
def test_needs_the_setting_and_a_demo_org(
    monkeypatch: pytest.MonkeyPatch, enabled: bool, is_demo: bool, allowed: bool
) -> None:
    monkeypatch.setattr(get_settings(), "people_features_enabled", enabled)
    assert people_allowed(user(is_demo)) is allowed


def test_require_people_is_a_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "people_features_enabled", True)
    with pytest.raises(HTTPException) as raised:
        require_people(user(is_demo=False))
    assert raised.value.status_code == 404
    require_people(user(is_demo=True))


def test_a_user_with_no_demo_flag_is_not_demo() -> None:
    plain = CurrentUser(
        user_id=uuid4(),
        email=None,
        full_name="x",
        role="admin",
        org_id=uuid4(),
        org_name="Dev Workspace",
    )
    assert plain.org_is_demo is False


async def test_profile_query_reads_the_orgs_demo_flag() -> None:
    class Conn:
        sql = ""

        async def execute(self, stmt):
            Conn.sql = str(stmt.compile(dialect=postgresql.dialect()))

            class Result:
                def mappings(self):
                    return self

                def first(self):
                    return None

            return Result()

    await account_queries.get_profile(Conn(), uuid4())
    assert "organisations.is_demo AS org_is_demo" in Conn.sql


@pytest.mark.usefixtures("no_db")
@pytest.mark.parametrize(("is_demo", "expected"), [(True, True), (False, False)])
async def test_me_says_whether_people_features_are_on(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, is_demo: bool, expected: bool
) -> None:
    monkeypatch.setattr(get_settings(), "people_features_enabled", True)
    user_id = uuid4()

    async def get_profile(conn: object, uid: UUID) -> dict:
        return {
            "id": uid,
            "org_id": uuid4(),
            "full_name": "Demo Consultant",
            "role": "consultant",
            "org_name": "Demo Search Partners",
            "org_is_demo": is_demo,
        }

    monkeypatch.setattr(auth, "get_profile", get_profile)
    res = await client.get(
        "/me", headers={"Authorization": f"Bearer {make_token(user_id)}"}
    )
    assert res.status_code == 200
    assert res.json()["people_features"] is expected
