from httpx import AsyncClient


async def test_preflight_from_frontend_is_allowed(client: AsyncClient) -> None:
    resp = await client.options(
        "/projects",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-credentials" not in resp.headers


async def test_preflight_from_unknown_origin_is_refused(client: AsyncClient) -> None:
    resp = await client.options(
        "/projects",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in resp.headers


async def test_request_id_is_exposed(client: AsyncClient) -> None:
    resp = await client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert resp.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "X-Request-ID" in resp.headers["access-control-expose-headers"]


async def test_preflight_allows_put_for_settings(client: AsyncClient) -> None:
    # PUT replaces the org's schedule settings whole.
    resp = await client.options(
        "/settings/schedule",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert resp.status_code == 200
    assert "PUT" in resp.headers["access-control-allow-methods"]
