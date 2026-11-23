import httpx
import pytest

from app.features.vacancies.sources.teamtailor import feed_url, fetch_jobs, get_feed
from tests.conftest import FIXTURES

# Cut down from Sokin's live feed; the third item is made up to cover a fully
# remote role with no locations.
FEED = (FIXTURES / "teamtailor_jobs.rss").read_text()
EMPTY_FEED = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<rss version="2.0" xmlns:tt="https://teamtailor.com/locations">'
    "<channel><title>Sokin</title></channel></rss>"
)


def serve(body: str, status: int = 200):
    return lambda req: httpx.Response(status, text=body)


async def test_fetch_jobs_maps_the_feed(mock_http) -> None:
    seen = mock_http(serve(FEED))
    jobs = await fetch_jobs("careers.sokin.com")

    assert str(seen[0].url) == "https://careers.sokin.com/jobs.rss"
    assert [j["source_job_id"] for j in jobs] == [
        "15e9f81c-f053-44b4-a936-a7c8d1a13622",
        "4a5a86f9-fbcf-4e96-920c-c28b9cd7df3a",
        "0b7c1f2e-4d5a-4e6b-9c8d-7e6f5a4b3c2d",
    ]
    first = jobs[0]
    assert first["source"] == "teamtailor"
    assert first["title"] == "Senior Programme Manager - Global Licensing"
    assert first["url"] == (
        "https://careers.sokin.com/jobs/8684786-senior-programme-manager-global-licensing"
    )
    assert first["location"] == "London, United Kingdom"
    assert first["workplace_model"] == "hybrid"
    assert first["employment_type"] is None
    assert first["posted_at"].isoformat() == "2026-11-06T23:04:27+00:00"
    assert first["closes_at"] is None
    assert first["description_extract"].startswith("We are looking for an ambitious")


async def test_every_location_is_listed_once(mock_http) -> None:
    mock_http(serve(FEED))
    jobs = await fetch_jobs("sokin")
    assert jobs[1]["location"] == "Medellin, Colombia; Mexico City, Mexico"
    assert jobs[2]["location"] is None
    assert jobs[2]["workplace_model"] == "remote"


@pytest.mark.parametrize(
    ("board", "url"),
    [
        ("sokin", "https://sokin.teamtailor.com/jobs.rss"),
        ("Careers.Sokin.com", "https://careers.sokin.com/jobs.rss"),
        ("sokin.teamtailor.com", "https://sokin.teamtailor.com/jobs.rss"),
    ],
)
def test_feed_url_takes_a_slug_or_a_host(board: str, url: str) -> None:
    assert feed_url(board) == url


@pytest.mark.parametrize(
    "board", ["127.0.0.1", "10.0.0.1", "printer.local", "../etc", "a/b"]
)
async def test_hosts_that_are_not_public_sites_are_never_fetched(
    mock_http, board: str
) -> None:
    seen = mock_http(serve(FEED))
    with pytest.raises(ValueError):
        await fetch_jobs(board)
    assert seen == []


async def test_items_missing_an_id_link_or_title_are_skipped(mock_http) -> None:
    broken = FEED.replace("<guid>15e9f81c-f053-44b4-a936-a7c8d1a13622</guid>", "")
    broken = broken.replace("<title>Head of Finance</title>", "<title>   </title>")
    mock_http(serve(broken))
    jobs = await fetch_jobs("sokin")
    assert [j["source_job_id"] for j in jobs] == [
        "4a5a86f9-fbcf-4e96-920c-c28b9cd7df3a"
    ]


async def test_bad_publish_date_is_left_blank(mock_http) -> None:
    mock_http(serve(FEED.replace("Fri, 06 Nov 2026 23:04:27 +0000", "soon")))
    assert (await fetch_jobs("sokin"))[0]["posted_at"] is None


@pytest.mark.parametrize(
    "body",
    [
        '<?xml version="1.0"?><rss version="2.0"><channel><title>Blog</title>'
        "</channel></rss>",
        "<html><body>Not a feed</body></html>",
        '<rss xmlns:tt="https://teamtailor.com/locations"><channel>',
        '<rss xmlns:tt="https://teamtailor.com/locations"></rss>',
    ],
)
async def test_feeds_that_are_not_teamtailor_raise(mock_http, body: str) -> None:
    mock_http(serve(body))
    with pytest.raises(ValueError):
        await fetch_jobs("sokin")


@pytest.mark.parametrize("status", [404, 500])
async def test_failed_fetch_raises(mock_http, status: int) -> None:
    mock_http(serve("", status))
    with pytest.raises(httpx.HTTPStatusError):
        await fetch_jobs("sokin")


async def test_empty_feed_returns_empty_list(mock_http) -> None:
    mock_http(serve(EMPTY_FEED))
    assert await fetch_jobs("sokin") == []
    assert (await get_feed("sokin"))["title"] == "Sokin"
