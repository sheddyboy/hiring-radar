import httpx
import pytest

from app.features.vacancies.sources.ashby import fetch_jobs
from tests.conftest import load_fixture


async def test_fetch_jobs_maps_fixture_and_skips_unlisted(mock_http) -> None:
    body = load_fixture("ashby_jobs.json")
    seen = mock_http(lambda req: httpx.Response(200, json=body))
    jobs = await fetch_jobs("ramp")

    assert seen[0].url.path == "/posting-api/job-board/ramp"
    assert [j["source_job_id"] for j in jobs] == [
        "34413f8d-26bf-4bbc-8ade-eb309a0e2245",
        "f564dcf9-9390-4a3f-896f-8047a5086040",
    ]
    first = jobs[0]
    assert first["source"] == "ashby"
    assert first["title"] == "Security Engineer, Cloud"
    assert first["url"].startswith("https://jobs.ashbyhq.com/ramp/")
    assert first["location"] == "New York, NY (HQ)"
    assert first["workplace_model"] == "hybrid"
    assert first["employment_type"] == "Full-time"
    assert first["posted_at"].isoformat() == "2026-04-07T17:12:35.753000+00:00"
    assert first["closes_at"] is None
    assert first["description_extract"].startswith("ABOUT RAMP")
    assert len(first["description_extract"]) <= 500


async def test_is_remote_used_when_workplace_missing(mock_http) -> None:
    raw = load_fixture("ashby_jobs.json")["jobs"][0] | {
        "workplaceType": None,
        "isRemote": True,
    }
    mock_http(lambda req: httpx.Response(200, json={"jobs": [raw]}))
    assert (await fetch_jobs("ramp"))[0]["workplace_model"] == "remote"


@pytest.mark.parametrize("status", [404, 500])
async def test_failed_fetch_raises(mock_http, status: int) -> None:
    mock_http(lambda req: httpx.Response(status, json={}))
    with pytest.raises(httpx.HTTPStatusError):
        await fetch_jobs("ramp")


async def test_empty_board_returns_empty_list(mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, json={"jobs": []}))
    assert await fetch_jobs("ramp") == []
