import httpx
import pytest

from app.features.vacancies.sources.greenhouse import fetch_jobs
from tests.conftest import load_fixture


async def test_fetch_jobs_maps_fixture(mock_http) -> None:
    seen = mock_http(
        lambda req: httpx.Response(200, json=load_fixture("greenhouse_jobs.json"))
    )
    jobs = await fetch_jobs("monzo")

    assert seen[0].url.path == "/v1/boards/monzo/jobs"
    assert seen[0].url.params["content"] == "true"
    assert [j["source_job_id"] for j in jobs] == ["7343996", "6635595"]
    first = jobs[0]
    assert first["source"] == "greenhouse"
    assert first["title"] == "Android Engineer"
    assert first["url"] == "https://job-boards.greenhouse.io/monzo/jobs/7343996"
    assert first["location"] == "Barcelona"
    assert first["posted_at"].isoformat() == "2025-10-21T08:12:57-04:00"
    # ATS APIs publish no closing date.
    assert first["closes_at"] is None
    extract = first["description_extract"]
    assert extract.startswith("🚀 We’re on a mission")
    assert "<" not in extract and "&lt;" not in extract
    assert len(extract) <= 500
    assert jobs[1]["title"] == "Backend Engineer III"


async def test_empty_board_returns_empty_list(mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, json={"jobs": [], "meta": {"total": 0}}))
    assert await fetch_jobs("monzo") == []


@pytest.mark.parametrize("status", [404, 500])
async def test_failed_fetch_raises(mock_http, status: int) -> None:
    mock_http(lambda req: httpx.Response(status, json={}))
    with pytest.raises(httpx.HTTPStatusError):
        await fetch_jobs("monzo")


async def test_unexpected_body_raises(mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, json={"unexpected": True}))
    with pytest.raises(ValueError):
        await fetch_jobs("monzo")
