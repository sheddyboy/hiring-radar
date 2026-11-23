import asyncio
import json

import httpx
import pytest

from app.config import get_settings
from app.features.vacancies.sources import probe
from app.features.vacancies.sources.probe import (
    candidate_slugs,
    linked_board_ok,
    mentions_domain,
    probe_ats,
    same_name,
)
from tests.conftest import FIXTURES, load_fixture


@pytest.mark.parametrize(
    ("domain", "name", "expected"),
    [
        ("sumup.com", "SumUp", ["sumup"]),
        ("allica.bank", "Allica Bank Ltd", ["allica", "allicabank", "allica-bank"]),
        ("acme.co.uk", "Acme Holdings Group plc", ["acme"]),
        ("curve.com", "Curve UK Limited", ["curve", "curveuk", "curve-uk"]),
    ],
)
def test_candidate_slugs(domain: str, name: str, expected: list[str]) -> None:
    assert candidate_slugs(domain, name) == expected


def test_same_name_ignores_case_spacing_and_suffixes() -> None:
    assert same_name("SumUp", "Sum Up Ltd")
    assert not same_name("Token", "Token Financial Technologies")
    assert not same_name("", "")


@pytest.mark.parametrize(
    ("body", "found"),
    [
        ("Apply at https://careers.sumup.com/jobs/1", True),
        ('{"url": "https://sumup.com"}', True),
        ("Visit sumup.com.", True),
        ("Visit notsumup.com today", False),
        ("Visit sumup.com.au today", False),
        ("Visit sumup.company today", False),
    ],
)
def test_mentions_domain(body: str, found: bool) -> None:
    assert mentions_domain(body, "sumup.com") is found


def routes(boards: dict[str, object]):
    # Serve the given bodies by URL path (strings as HTML, the rest as JSON);
    # everything else is a 404.
    def handler(request: httpx.Request) -> httpx.Response:
        key = f"{request.url.host}{request.url.path}"
        if key not in boards:
            return httpx.Response(404)
        body = boards[key]
        if isinstance(body, str):
            return httpx.Response(200, text=body)
        return httpx.Response(200, json=body)

    return handler


def ashby_page(site: str) -> str:
    # The hosted board page, naming the organisation's website.
    page = (FIXTURES / "ashby_board_page.html").read_text()
    return page.replace("https://www.quantexa.com/", site)


async def test_sumup_found_by_greenhouse_board_name(mock_http) -> None:
    seen = mock_http(
        routes(
            {
                "boards-api.greenhouse.io/v1/boards/sumup": load_fixture(
                    "greenhouse_board.json"
                )
            }
        )
    )
    assert await probe_ats("sumup.com", "SumUp") == ("greenhouse", "sumup")
    # All providers are checked at once: Greenhouse, both Lever hosts, Ashby,
    # Teamtailor and Workable.
    assert len(seen) == 6


async def test_greenhouse_board_with_other_name_needs_domain(mock_http) -> None:
    mock_http(
        routes(
            {
                "boards-api.greenhouse.io/v1/boards/monzo": {"name": "Monzo Bank"},
                "boards-api.greenhouse.io/v1/boards/monzo/jobs": load_fixture(
                    "greenhouse_jobs.json"
                ),
            }
        )
    )
    # The jobs link to monzo.com, so the board is Monzo's.
    assert await probe_ats("monzo.com", "Monzo") == ("greenhouse", "monzo")


async def test_lever_board_accepted_when_jobs_name_the_domain(mock_http) -> None:
    postings = load_fixture("lever_postings.json")
    mock_http(routes({"api.lever.co/v0/postings/palantir": postings}))
    assert await probe_ats("palantir.com", "Palantir") == ("lever", "palantir")


async def test_someone_elses_board_is_rejected(mock_http) -> None:
    # A "token" board exists, but nothing in it points at token.io.
    postings = load_fixture("lever_postings.json")
    mock_http(
        routes(
            {
                "api.lever.co/v0/postings/token": postings,
                "boards-api.greenhouse.io/v1/boards/token": {"name": "Token Inc"},
                "boards-api.greenhouse.io/v1/boards/token/jobs": {"jobs": []},
            }
        )
    )
    assert await probe_ats("token.io", "Token Financial") is None


async def test_empty_ashby_board_is_rejected(mock_http) -> None:
    mock_http(
        routes(
            {
                "api.ashbyhq.com/posting-api/job-board/ramp": {
                    "apiVersion": "1",
                    "jobs": [],
                }
            }
        )
    )
    assert await probe_ats("ramp.com", "Ramp") is None


async def test_ashby_board_accepted(mock_http) -> None:
    board = load_fixture("ashby_jobs.json")
    mock_http(routes({"api.ashbyhq.com/posting-api/job-board/ramp": board}))
    assert await probe_ats("ramp.com", "Ramp") == ("ashby", "ramp")


async def test_ashby_board_accepted_by_its_website(mock_http) -> None:
    # The jobs never mention quantexa.com, but the hosted page names the site.
    mock_http(
        routes(
            {
                "api.ashbyhq.com/posting-api/job-board/quantexa": load_fixture(
                    "ashby_jobs.json"
                ),
                "jobs.ashbyhq.com/quantexa": ashby_page("https://www.quantexa.com/"),
            }
        )
    )
    assert await probe_ats("quantexa.com", "Quantexa") == ("ashby", "quantexa")


async def test_ashby_website_that_redirects_to_the_company(mock_http) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = f"{request.url.host}{request.url.path}"
        if url == "api.ashbyhq.com/posting-api/job-board/marshmallow":
            return httpx.Response(200, json=load_fixture("ashby_jobs.json"))
        if url == "jobs.ashbyhq.com/marshmallow":
            return httpx.Response(200, text=ashby_page("https://www.marshmallow.co"))
        if request.url.host == "www.marshmallow.co":
            headers = {"Location": "https://www.marshmallow.com/"}
            return httpx.Response(301, headers=headers)
        if request.url.host == "www.marshmallow.com":
            return httpx.Response(200, text="<p>Marshmallow</p>")
        return httpx.Response(404)

    mock_http(handler)
    assert await probe_ats("marshmallow.com", "Marshmallow") == (
        "ashby",
        "marshmallow",
    )


def rebranded_abound(request: httpx.Request) -> httpx.Response:
    # Abound moved to getabound.com: its board names the new site, its old
    # domain redirects there, and the new site redirects nowhere.
    url = f"{request.url.host}{request.url.path}"
    if url == "api.ashbyhq.com/posting-api/job-board/abound":
        return httpx.Response(200, json=load_fixture("ashby_jobs.json"))
    if url == "jobs.ashbyhq.com/abound":
        return httpx.Response(200, text=ashby_page("https://www.getabound.com"))
    if request.url.host in {"meetabound.com", "www.meetabound.com"}:
        headers = {"Location": "https://www.getabound.com/"}
        return httpx.Response(301, headers=headers)
    if request.url.host == "www.getabound.com":
        return httpx.Response(200, text="<p>Abound</p>")
    return httpx.Response(404)


FEED = (FIXTURES / "teamtailor_jobs.rss").read_text()
MOTO_FEED = FEED.replace("Sokin", "Moto").replace("careers.sokin.com", "jobs.moto.io")
EMPTY_FEED = (
    '<rss version="2.0" xmlns:tt="https://teamtailor.com/locations">'
    "<channel><title>Sokin</title></channel></rss>"
)


def teamtailor(feeds: dict[str, str]):
    # Serve Teamtailor feeds by host; everything else is a 404.
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/jobs.rss" and request.url.host in feeds:
            return httpx.Response(200, text=feeds[request.url.host])
        return httpx.Response(404)

    return handler


async def test_sokin_found_by_its_teamtailor_feed(mock_http) -> None:
    mock_http(teamtailor({"sokin.teamtailor.com": FEED}))
    assert await probe_ats("sokin.com", "Sokin") == ("teamtailor", "sokin")


async def test_teamtailor_feed_named_by_its_role_links(mock_http) -> None:
    feed = FEED.replace("<title>Sokin</title>", "<title>Sokin Global</title>")
    mock_http(teamtailor({"sokin.teamtailor.com": feed}))
    assert await probe_ats("sokin.com", "Sokin") == ("teamtailor", "sokin")


async def test_someone_elses_teamtailor_feed_is_rejected(mock_http) -> None:
    feed = FEED.replace("<title>Sokin</title>", "<title>Sokin Studios</title>")
    mock_http(teamtailor({"sokin.teamtailor.com": feed}))
    assert await probe_ats("sokin.io", "Sokin") is None


async def test_empty_teamtailor_feed_is_rejected(mock_http) -> None:
    mock_http(teamtailor({"sokin.teamtailor.com": EMPTY_FEED}))
    assert await probe_ats("sokin.com", "Sokin") is None


@pytest.mark.parametrize(
    ("board", "feeds", "reason"),
    [
        # The company's own careers host, even with no roles open.
        ("careers.sokin.com", {"careers.sokin.com": EMPTY_FEED}, "ok"),
        # Another company's site, as Sokin's page links moto.teamtailor.com.
        ("moto", {"moto.teamtailor.com": MOTO_FEED}, "not_company"),
        # The company's name on its Teamtailor host.
        ("sokin", {"sokin.teamtailor.com": FEED}, "ok"),
        # The company's name, but nothing open on a host that isn't its own.
        ("sokin", {"sokin.teamtailor.com": EMPTY_FEED}, "not_company"),
        ("gone", {}, "missing"),
    ],
)
async def test_linked_teamtailor_board_must_be_the_companys(
    mock_http, spans, board: str, feeds: dict[str, str], reason: str
) -> None:
    mock_http(teamtailor(feeds))
    ok = await linked_board_ok("teamtailor", board, "sokin.com", "Sokin")
    assert ok == (reason == "ok")
    (check,) = spans.get_finished_spans()
    assert output(check)["reason"] == reason


WORKABLE_JOBS = load_fixture("workable_jobs.json")
WITHPLUM = load_fixture("workable_account.json")
# The "plum" Workable account is a smart-home company, not Plum the fintech.
SMART_HOME_PLUM = {"subdomain": "plum", "name": "Plum", "url": "http://plumlife.com"}


def workable(accounts: dict[str, dict | None]):
    # Serve each account's widget and details by slug; None means no website.
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        for slug, account in accounts.items():
            if path == f"/api/v1/widget/accounts/{slug}":
                return httpx.Response(200, json=WORKABLE_JOBS)
            if path == f"/api/v1/accounts/{slug}":
                return httpx.Response(200, json=account or {"subdomain": slug})
        return httpx.Response(404)

    return handler


async def test_plum_found_by_its_workable_website(mock_http) -> None:
    # Both slugs exist; only withplum's account gives withplum.com.
    mock_http(workable({"withplum": WITHPLUM, "plum": SMART_HOME_PLUM}))
    assert await probe_ats("withplum.com", "Plum") == ("workable", "withplum")


async def test_workable_account_with_the_same_name_is_rejected(mock_http) -> None:
    mock_http(workable({"plum": SMART_HOME_PLUM}))
    assert await probe_ats("withplum.com", "Plum") is None


async def test_workable_account_without_a_website_needs_the_domain(
    mock_http,
) -> None:
    mock_http(workable({"withplum": None}))
    # The fixture's ads never mention withplum.com.
    assert await probe_ats("withplum.com", "Plum") is None


async def test_empty_workable_board_is_rejected(mock_http) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/widget/accounts/withplum":
            return httpx.Response(200, json={"name": "Plum Fintech", "jobs": []})
        if request.url.path == "/api/v1/accounts/withplum":
            return httpx.Response(200, json=WITHPLUM)
        return httpx.Response(404)

    mock_http(handler)
    assert await probe_ats("withplum.com", "Plum") is None


@pytest.mark.parametrize(
    ("board", "accounts", "reason"),
    [
        ("withplum", {"withplum": WITHPLUM}, "ok"),
        ("plum", {"plum": SMART_HOME_PLUM}, "site_mismatch"),
        ("withplum", {"withplum": None}, "no_site_listed"),
        ("gone", {}, "missing"),
    ],
)
async def test_linked_workable_board_is_checked_by_its_website(
    mock_http, spans, board: str, accounts: dict, reason: str
) -> None:
    mock_http(workable(accounts))
    ok = await linked_board_ok("workable", board, "withplum.com", "Plum")
    assert ok == (reason in {"ok", "no_site_listed"})
    (check,) = spans.get_finished_spans()
    assert output(check)["reason"] == reason


def output(span) -> dict:
    return json.loads(span.attributes["output.value"])


async def test_linked_board_on_the_site_the_company_domain_redirects_to(
    mock_http, spans
) -> None:
    mock_http(rebranded_abound)
    assert await linked_board_ok("ashby", "abound", "meetabound.com")
    (check,) = spans.get_finished_spans()
    assert output(check) == {
        "count": 1,
        "ok": True,
        "reason": "ok",
        "site": "https://www.getabound.com",
        "site_domain": "getabound.com",
        "company_domain": "meetabound.com",
        "site_lands_on": "getabound.com",
        "company_lands_on": "getabound.com",
    }


async def test_probing_finds_the_board_of_a_rebranded_company(mock_http) -> None:
    mock_http(rebranded_abound)
    assert await probe_ats("meetabound.com", "Abound") == ("ashby", "abound")


async def test_linked_board_of_another_company_says_why(mock_http, spans) -> None:
    mock_http(
        routes(
            {
                "api.ashbyhq.com/posting-api/job-board/primer": load_fixture(
                    "ashby_jobs.json"
                ),
                "jobs.ashbyhq.com/primer": ashby_page("https://primer.com/careers"),
                "primer.com/careers": "<p>Primer</p>",
                "primer.io/": "<p>Primer IO</p>",
            }
        )
    )
    assert not await linked_board_ok("ashby", "primer", "primer.io")
    (check,) = spans.get_finished_spans()
    found = output(check)
    assert check.attributes["result_count"] == 0
    assert found["reason"] == "site_mismatch"
    assert found["site_domain"] == "primer.com"
    assert found["company_lands_on"] == "primer.io"


async def test_dead_linked_board_says_missing(mock_http, spans) -> None:
    mock_http(routes({}))
    assert not await linked_board_ok("greenhouse", "gone", "acme.com")
    (check,) = spans.get_finished_spans()
    assert output(check) == {"count": 0, "ok": False, "reason": "missing"}


async def test_ashby_board_of_another_company_with_the_same_name(mock_http) -> None:
    # The "primer" board is Primer, but primer.com, not primer.io.
    mock_http(
        routes(
            {
                "api.ashbyhq.com/posting-api/job-board/primer": load_fixture(
                    "ashby_jobs.json"
                ),
                "jobs.ashbyhq.com/primer": ashby_page("https://primer.com/careers"),
                "primer.com/careers": "<p>Primer</p>",
            }
        )
    )
    assert await probe_ats("primer.io", "Primer") is None


async def test_ashby_website_that_is_not_a_public_site_is_not_followed(
    mock_http,
) -> None:
    seen = mock_http(
        routes(
            {
                "api.ashbyhq.com/posting-api/job-board/acme": load_fixture(
                    "ashby_jobs.json"
                ),
                "jobs.ashbyhq.com/acme": ashby_page("http://localhost:8000/"),
            }
        )
    )
    assert await probe_ats("acme.com", "Acme") is None
    assert all(r.url.host != "localhost" for r in seen)


async def test_nothing_found(mock_http) -> None:
    seen = mock_http(routes({}))
    assert await probe_ats("allica.bank", "Allica Bank") is None
    # Three slugs: Greenhouse, both Lever hosts, Ashby, Teamtailor and Workable
    # for each.
    assert len(seen) == 18


async def test_bad_bodies_are_not_boards(mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, text="<html>not json</html>"))
    assert await probe_ats("sumup.com", "SumUp") is None


async def test_earlier_provider_wins_when_several_match(mock_http) -> None:
    # Greenhouse comes before Ashby in PROBES, as when probing ran in order.
    mock_http(
        routes(
            {
                "boards-api.greenhouse.io/v1/boards/ramp": {"name": "Ramp"},
                "api.ashbyhq.com/posting-api/job-board/ramp": load_fixture(
                    "ashby_jobs.json"
                ),
            }
        )
    )
    assert await probe_ats("ramp.com", "Ramp") == ("greenhouse", "ramp")


async def test_slow_probe_gives_up_at_the_deadline(mock_http, monkeypatch) -> None:
    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(404)

    mock_http(hang)
    quick = get_settings().model_copy(update={"http_check_seconds": 0.05})
    monkeypatch.setattr(probe, "get_settings", lambda: quick)
    assert await probe_ats("ramp.com", "Ramp") is None


async def test_probe_span_lists_what_it_tried(mock_http, spans) -> None:
    mock_http(routes({"boards-api.greenhouse.io/v1/boards/ramp": {"name": "Ramp"}}))
    assert await probe_ats("ramp.com", "Ramp") == ("greenhouse", "ramp")
    (span,) = spans.get_finished_spans()
    assert output(span) == {
        "count": 1,
        "name": "Ramp",
        "slugs": ["ramp"],
        "tried": {
            "greenhouse/ramp": True,
            "lever/ramp": False,
            "ashby/ramp": False,
            "teamtailor/ramp": False,
            "workable/ramp": False,
        },
        "timed_out": False,
        "found": "greenhouse/ramp",
    }


async def test_probe_span_says_it_timed_out(mock_http, monkeypatch, spans) -> None:
    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(404)

    mock_http(hang)
    quick = get_settings().model_copy(update={"http_check_seconds": 0.05})
    monkeypatch.setattr(probe, "get_settings", lambda: quick)
    assert await probe_ats("ramp.com", "Ramp") is None
    (span,) = spans.get_finished_spans()
    assert output(span)["timed_out"] is True
    assert output(span)["found"] is None
