import json
from pathlib import Path

import httpx
import pytest

from app.features.vacancies.sources import SOURCES
from app.features.vacancies.sources.detect import (
    DETECTED_PROVIDERS,
    boards_from_html,
    detect_boards,
    detect_from_url,
)
from tests.conftest import FIXTURES


def page(name: str) -> str:
    return Path(FIXTURES / name).read_text()


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://boards.greenhouse.io/monzo", ("greenhouse", "monzo")),
        (
            "https://job-boards.greenhouse.io/monzo/jobs/7343996",
            ("greenhouse", "monzo"),
        ),
        (
            "https://boards.greenhouse.io/embed/job_board?for=monzo",
            ("greenhouse", "monzo"),
        ),
        ("https://jobs.lever.co/palantir", ("lever", "palantir")),
        ("https://jobs.eu.lever.co/acme/abc-123", ("lever", "acme")),
        ("jobs.ashbyhq.com/ramp", ("ashby", "ramp")),
        ("https://JOBS.ASHBYHQ.COM/ramp/embed", ("ashby", "ramp")),
        ("https://boards.greenhouse.io/embed/job_board", None),
        ("https://jobs.lever.co/", None),
        ("https://acme.com/careers", None),
        ("https://greenhouse.io/monzo", None),
        ("https://sokin.teamtailor.com/jobs", ("teamtailor", "sokin")),
        ("SOKIN.teamtailor.com", ("teamtailor", "sokin")),
        ("https://app.teamtailor.com/companies/abc", None),
        ("https://www.teamtailor.com/", None),
        ("https://sokin.na.teamtailor.com/", None),
        ("https://assets-aws.teamtailor-cdn.com/x.js", None),
        ("https://apply.workable.com/withplum/", ("workable", "withplum")),
        ("https://apply.workable.com/withplum/j/6671EA9508/", ("workable", "withplum")),
        ("https://withplum.workable.com/jobs/123", ("workable", "withplum")),
        ("https://apply.workable.com/j/6671EA9508", None),
        ("https://apply.workable.com/", None),
        ("https://www.workable.com/", None),
        ("https://jobs.workable.com/view/abc", None),
    ],
)
def test_detect_from_url(url: str, expected: tuple[str, str] | None) -> None:
    assert detect_from_url(url) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("careers_greenhouse_embed.html", [("greenhouse", "northwindpay")]),
        ("careers_lever_link.html", [("lever", "acme-analytics")]),
        ("careers_ashby_link.html", [("ashby", "brightline")]),
        ("careers_no_ats.html", []),
        # Sokin's page links another company's Teamtailor site.
        ("careers_teamtailor.html", [("teamtailor", "moto")]),
    ],
)
def test_boards_from_html(name: str, expected: list[tuple[str, str]]) -> None:
    assert boards_from_html(page(name)) == expected


def test_boards_from_html_lists_every_board_once_in_page_order() -> None:
    # Multiverse's page links its subsidiary's board; the company's own may
    # come later, so detection keeps them all for refresh to check.
    body = (
        '<a href="https://jobs.ashbyhq.com/stackfuel">Berlin</a>'
        '<a href="https://jobs.ashbyhq.com/stackfuel/123">Role</a>'
        '<a href="https://jobs.ashbyhq.com/multiverse">London</a>'
    )
    assert boards_from_html(body) == [("ashby", "stackfuel"), ("ashby", "multiverse")]


def test_detect_finds_link_far_down_a_big_page() -> None:
    # Primer's careers page links its Ashby board past character 225,000;
    # a scan of only the page head missed it.
    filler = "<p>" + "Our values and culture. " * 12_000 + "</p>"
    big = filler + page("careers_ashby_link.html")
    assert len(big) > 250_000
    assert boards_from_html(big) == [("ashby", "brightline")]


async def test_detect_boards_skips_fetch_for_board_url(mock_http) -> None:
    seen = mock_http(lambda req: httpx.Response(500))
    assert await detect_boards("https://jobs.lever.co/acme") == [("lever", "acme")]
    assert seen == []


async def test_detect_boards_reads_careers_page(mock_http) -> None:
    body = page("careers_greenhouse_embed.html")
    mock_http(lambda req: httpx.Response(200, text=body))
    assert await detect_boards("https://northwindpay.com/careers") == [
        ("greenhouse", "northwindpay")
    ]


async def test_detect_boards_follows_redirect_to_board(mock_http) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "acme.com":
            location = "https://jobs.ashbyhq.com/acme"
            return httpx.Response(302, headers={"Location": location})
        return httpx.Response(200, text="<html></html>")

    mock_http(handler)
    assert await detect_boards("https://acme.com/careers") == [("ashby", "acme")]


async def test_detect_span_lists_boards_and_how_they_were_found(
    mock_http, spans
) -> None:
    body = page("careers_greenhouse_embed.html")
    mock_http(lambda req: httpx.Response(200, text=body))
    await detect_boards("https://northwindpay.com/careers")
    (span,) = spans.get_finished_spans()
    assert json.loads(span.attributes["output.value"]) == {
        "count": 1,
        "boards": ["greenhouse/northwindpay"],
        "via": "html",
        "final_url": "https://northwindpay.com/careers",
    }


async def test_detect_span_names_unsupported_platforms(mock_http, spans) -> None:
    body = (
        '<script src="https://assets-aws.teamtailor-cdn.com/careersite.js"></script>'
        '<a href="https://acme.jobs.personio.de/">Jobs</a>'
        '<a href="https://notteamtailor.com/">Not a platform</a>'
    )
    mock_http(lambda req: httpx.Response(200, text=body))
    assert await detect_boards("https://careers.acme.com/") == []
    (span,) = spans.get_finished_spans()
    output = json.loads(span.attributes["output.value"])
    # No feed link, so not a Teamtailor site we can read; Personio is named.
    assert output["unsupported"] == ["personio"]


async def test_detect_span_says_the_page_did_not_load(mock_http, spans) -> None:
    mock_http(lambda req: httpx.Response(404))
    await detect_boards("https://acme.com/careers")
    (span,) = spans.get_finished_spans()
    assert json.loads(span.attributes["output.value"]) == {
        "count": 0,
        "via": "load_failed",
        "error": "HTTPStatusError",
    }


async def test_teamtailor_site_gives_its_own_feed_first(mock_http) -> None:
    body = page("careers_teamtailor.html")
    mock_http(lambda req: httpx.Response(200, text=body))
    assert await detect_boards("https://careers.sokin.com/") == [
        ("teamtailor", "careers.sokin.com"),
        ("teamtailor", "moto"),
    ]


async def test_teamtailor_feed_on_its_own_host_gives_the_slug(mock_http) -> None:
    body = page("careers_teamtailor.html").replace(
        "careers.sokin.com/jobs.rss", "sokin.teamtailor.com/jobs.rss"
    )
    mock_http(lambda req: httpx.Response(200, text=body))
    boards = await detect_boards("https://acme.com/careers")
    assert boards[0] == ("teamtailor", "sokin")


async def test_rss_link_without_teamtailor_assets_is_not_a_board(mock_http) -> None:
    body = page("careers_teamtailor.html").replace("teamtailor-cdn.com", "cdn.example")
    mock_http(lambda req: httpx.Response(200, text=body))
    assert await detect_boards("https://careers.sokin.com/") == [("teamtailor", "moto")]


async def test_detect_boards_follows_redirect_to_teamtailor(mock_http) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "acme.com":
            location = "https://acme.teamtailor.com/"
            return httpx.Response(302, headers={"Location": location})
        return httpx.Response(200, text="<html></html>")

    mock_http(handler)
    assert await detect_boards("https://acme.com/careers") == [("teamtailor", "acme")]


async def test_detect_boards_finds_a_workable_link(mock_http) -> None:
    body = '<footer><a href="https://apply.workable.com/withplum/">Career</a></footer>'
    mock_http(lambda req: httpx.Response(200, text=body))
    assert await detect_boards("https://withplum.com/") == [("workable", "withplum")]


async def test_detect_boards_page_without_ats(mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, text=page("careers_no_ats.html")))
    assert await detect_boards("https://harbour.example/careers") == []


async def test_detect_boards_load_failure_returns_nothing(mock_http) -> None:
    mock_http(lambda req: httpx.Response(404))
    assert await detect_boards("https://acme.com/careers") == []


def test_every_detected_provider_has_a_source() -> None:
    assert DETECTED_PROVIDERS == set(SOURCES)
