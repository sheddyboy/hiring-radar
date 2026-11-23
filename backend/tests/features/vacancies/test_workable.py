import httpx
import pytest

from app.features.vacancies.sources.workable import fetch_jobs, get_account
from tests.conftest import load_fixture

# Cut down from Plum's (withplum) live widget; "Senior Data Analyst" is made
# up to cover a remote contract role with no city.
JOBS = load_fixture("workable_jobs.json")


async def test_fetch_jobs_gives_one_job_per_shortcode(mock_http) -> None:
    seen = mock_http(lambda req: httpx.Response(200, json=JOBS))
    jobs = await fetch_jobs("withplum")

    assert seen[0].url.path == "/api/v1/widget/accounts/withplum"
    assert seen[0].url.params["details"] == "true"
    assert [j["source_job_id"] for j in jobs] == [
        "101E7D62A8",
        "6671EA9508",
        "AB12CD34EF",
    ]
    first = jobs[0]
    assert first["source"] == "workable"
    assert first["title"] == "Staff AI Engineer"
    assert first["url"] == "https://apply.workable.com/j/101E7D62A8"
    # Listed once per place in the widget, so the places are joined.
    assert first["location"] == (
        "London, United Kingdom; Athens, Greece; Nicosia, Cyprus"
    )
    assert first["workplace_model"] is None
    assert first["employment_type"] is None
    assert first["posted_at"].isoformat() == "2026-11-08T00:00:00+00:00"
    assert first["closes_at"] is None
    assert first["description_extract"].startswith("About the role Join Plum")


async def test_remote_contract_role_without_a_city(mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, json=JOBS))
    analyst = (await fetch_jobs("withplum"))[2]
    assert analyst["workplace_model"] == "remote"
    assert analyst["employment_type"] == "Contract"
    assert analyst["location"] == "United Kingdom"


async def test_hidden_places_are_left_out(mock_http) -> None:
    body = load_fixture("workable_jobs.json")
    body["jobs"][3]["locations"].append(
        {"country": "Spain", "city": "Madrid", "hidden": True}
    )
    mock_http(lambda req: httpx.Response(200, json=body))
    assert (await fetch_jobs("withplum"))[1]["location"] == "Athens, Greece"


@pytest.mark.parametrize("status", [404, 500])
async def test_failed_fetch_raises(mock_http, status: int) -> None:
    mock_http(lambda req: httpx.Response(status, json={}))
    with pytest.raises(httpx.HTTPStatusError):
        await fetch_jobs("withplum")


async def test_bad_body_raises(mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, json={"jobs": [{"title": "x"}]}))
    with pytest.raises(ValueError):
        await fetch_jobs("withplum")


async def test_bad_board_is_never_fetched(mock_http) -> None:
    seen = mock_http(lambda req: httpx.Response(200, json=JOBS))
    with pytest.raises(ValueError):
        await fetch_jobs("../withplum")
    assert seen == []


async def test_empty_board_returns_empty_list(mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, json={"name": "Plum", "jobs": []}))
    assert await fetch_jobs("withplum") == []


async def test_account_gives_the_company_website(mock_http) -> None:
    seen = mock_http(
        lambda req: httpx.Response(200, json=load_fixture("workable_account.json"))
    )
    assert (await get_account("withplum"))["url"] == "https://withplum.com"
    assert seen[0].url.path == "/api/v1/accounts/withplum"
