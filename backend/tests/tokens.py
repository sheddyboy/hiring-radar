"""Mint Supabase-style JWTs signed with a local test key."""

import time
from uuid import UUID

import jwt
from cryptography.hazmat.primitives.asymmetric import ec

TEST_KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())
ISSUER = "https://test.supabase.co/auth/v1"


def make_token(
    user_id: UUID,
    *,
    key: ec.EllipticCurvePrivateKey = TEST_KEY,
    audience: str = "authenticated",
    issuer: str = ISSUER,
    expires_in: int = 3600,
) -> str:
    now = int(time.time())
    claims = {
        "sub": str(user_id),
        "email": "consultant@example.com",
        "aud": audience,
        "iss": issuer,
        "iat": now,
        "exp": now + expires_in,
        "role": "authenticated",
    }
    return jwt.encode(claims, key, algorithm="ES256", headers={"kid": "test"})
