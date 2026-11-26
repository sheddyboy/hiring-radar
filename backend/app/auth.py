import asyncio
import logging
from functools import lru_cache
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.db import get_conn, open_conn
from app.features.accounts.queries import get_profile
from app.logging import org_id_var

logger = logging.getLogger(__name__)

AUDIENCE = "authenticated"
ALGORITHMS = ["ES256", "RS256"]

bearer = HTTPBearer(auto_error=False)


class CurrentUser(BaseModel):
    user_id: UUID
    email: str | None
    full_name: str
    role: str
    org_id: UUID
    org_name: str
    # Only demo orgs may use people features (slice 29).
    org_is_demo: bool = False


def issuer() -> str:
    return f"{get_settings().supabase_url.rstrip('/')}/auth/v1"


@lru_cache
def get_jwks_client() -> jwt.PyJWKClient:
    # Caches Supabase public signing keys, refetching when an unknown kid appears.
    return jwt.PyJWKClient(f"{issuer()}/.well-known/jwks.json", lifespan=3600)


def get_signing_key(token: str) -> jwt.PyJWK:
    return get_jwks_client().get_signing_key_from_jwt(token)


async def decode_token(token: str) -> dict:
    try:
        key = await asyncio.to_thread(get_signing_key, token)
        return jwt.decode(
            token,
            key.key,
            algorithms=ALGORITHMS,
            audience=AUDIENCE,
            issuer=issuer(),
            options={"require": ["exp", "sub", "aud", "iss"]},
        )
    except jwt.PyJWTError as exc:
        logger.warning("Rejected token: %s", type(exc).__name__)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from exc


async def load_user(
    credentials: HTTPAuthorizationCredentials | None, conn: AsyncConnection
) -> CurrentUser:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing token")
    claims = await decode_token(credentials.credentials)
    try:
        user_id = UUID(claims["sub"])
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from exc
    profile = await get_profile(conn, user_id)
    if profile is None:
        logger.warning("Signed-in user has no profile: %s", user_id)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No profile for this user")
    org_id_var.set(str(profile["org_id"]))
    return CurrentUser(
        user_id=user_id,
        email=claims.get("email"),
        full_name=profile["full_name"],
        role=profile["role"],
        org_id=profile["org_id"],
        org_name=profile["org_name"],
        org_is_demo=profile.get("org_is_demo", False),
    )


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    conn: Annotated[AsyncConnection, Depends(get_conn)],
) -> CurrentUser:
    return await load_user(credentials, conn)


async def get_stream_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> CurrentUser:
    # For streaming responses: a request-scoped connection would stay open for the
    # whole stream, so the user is loaded in its own short transaction instead.
    async with open_conn() as conn:
        return await load_user(credentials, conn)
