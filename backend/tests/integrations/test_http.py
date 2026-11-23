import httpx
import pytest

from app.integrations.http import request


async def test_retries_server_errors_then_succeeds(mock_http) -> None:
    statuses = iter([503, 429, 200])
    seen = mock_http(lambda req: httpx.Response(next(statuses), json={"ok": True}))
    response = await request("GET", "https://example.com/x")
    assert response.json() == {"ok": True}
    assert len(seen) == 3


async def test_gives_up_after_max_retries(mock_http) -> None:
    seen = mock_http(lambda req: httpx.Response(503))
    with pytest.raises(httpx.HTTPStatusError):
        await request("GET", "https://example.com/x")
    assert len(seen) == 3


async def test_client_errors_are_not_retried(mock_http) -> None:
    seen = mock_http(lambda req: httpx.Response(404))
    with pytest.raises(httpx.HTTPStatusError):
        await request("GET", "https://example.com/x")
    assert len(seen) == 1


async def test_network_errors_are_retried(mock_http) -> None:
    calls = iter([httpx.ConnectError("down"), httpx.Response(200, json={})])

    def handler(req: httpx.Request) -> httpx.Response:
        result = next(calls)
        if isinstance(result, Exception):
            raise result
        return result

    seen = mock_http(handler)
    await request("GET", "https://example.com/x")
    assert len(seen) == 2
