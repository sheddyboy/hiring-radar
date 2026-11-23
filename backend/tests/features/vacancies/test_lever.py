import httpx
import pytest

from app.features.vacancies.sources.lever import fetch_jobs
from tests.conftest import load_fixture


async def test_fetch_jobs_maps_fixture(mock_http) -> None:
    body = load_fixture("lever_postings.json")
    seen = mock_http(lambda req: httpx.Response(200, json=body))
    jobs = await fetch_jobs("palantir")

    assert seen[0].url.host == "api.lever.co"
    assert seen[0].url.path == "/v0/postings/palantir"
    assert seen[0].url.params["mode"] == "json"
    first, second = jobs
    assert first["source"] == "lever"
    assert first["source_job_id"] == "6ed76ce8-4156-4b60-b120-403538bd66cd"
    assert first["title"] == "Administrative Business Partner"
    assert first["url"].startswith("https://jobs.lever.co/palantir/")
    assert first["location"] == "Singapore, Singapore"
    assert first["workplace_model"] == "hybrid"
    assert first["employment_type"] == "Full-time"
    assert first["posted_at"].tzinfo is not None
    assert first["closes_at"] is None
    assert first["description_extract"].startswith("A World-Changing Company")
    assert len(first["description_extract"]) <= 500
    assert second["workplace_model"] == "remote"


async def test_falls_back_to_eu_host_on_404(mock_http) -> None:
    body = load_fixture("lever_postings.json")

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "api.lever.co":
            return httpx.Response(404, json={"ok": False})
        return httpx.Response(200, json=body)

    seen = mock_http(handler)
    jobs = await fetch_jobs("acme")
    assert [r.url.host for r in seen] == ["api.lever.co", "api.eu.lever.co"]
    assert len(jobs) == 2


async def test_missing_on_both_hosts_raises(mock_http) -> None:
    seen = mock_http(lambda req: httpx.Response(404, json={"ok": False}))
    with pytest.raises(httpx.HTTPStatusError):
        await fetch_jobs("acme")
    assert len(seen) == 2


async def test_server_error_does_not_try_eu(mock_http) -> None:
    seen = mock_http(lambda req: httpx.Response(500, json={}))
    with pytest.raises(httpx.HTTPStatusError):
        await fetch_jobs("acme")
    assert {r.url.host for r in seen} == {"api.lever.co"}


async def test_empty_board_returns_empty_list(mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, json=[]))
    assert await fetch_jobs("acme") == []
