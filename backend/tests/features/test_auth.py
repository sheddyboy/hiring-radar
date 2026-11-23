from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.auth import decode_token
from tests.tokens import OTHER_KEY, make_token


async def test_valid_token_decodes() -> None:
    user_id = uuid4()
    claims = await decode_token(make_token(user_id))
    assert claims["sub"] == str(user_id)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"expires_in": -60},
        {"audience": "anon"},
        {"issuer": "https://evil.supabase.co/auth/v1"},
        {"key": OTHER_KEY},
    ],
    ids=["expired", "wrong_audience", "wrong_issuer", "bad_signature"],
)
async def test_bad_tokens_rejected(kwargs: dict) -> None:
    with pytest.raises(HTTPException) as exc:
        await decode_token(make_token(uuid4(), **kwargs))
    assert exc.value.status_code == 401


async def test_garbage_token_rejected() -> None:
    with pytest.raises(HTTPException) as exc:
        await decode_token("not-a-jwt")
    assert exc.value.status_code == 401
