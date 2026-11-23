"""Find a company's ATS board when its careers page shows none, by trying slugs
from its domain and name against the Greenhouse, Lever, Ashby, Teamtailor and
Workable public feeds. A guessed slug may be someone else's board, so a board
is only accepted when it clearly belongs to the company. Also checks boards a
careers page links, which can be stale or a subsidiary's. No LLM."""

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.config import get_settings
from app.features.companies.domains import domain_from_url
from app.features.companies.schemas import BOARD_RE
from app.features.vacancies.sources import (
    ashby,
    greenhouse,
    lever,
    teamtailor,
    workable,
)
from app.integrations.http import request
from app.tracing import set_tool_result, tool_span

logger = logging.getLogger(__name__)

# Each slug costs about seven requests, all sent at once, so only the
# likeliest few are tried.
MAX_SLUGS = 3
LEGAL_SUFFIXES = {"ltd", "limited", "plc", "inc", "llc", "group", "holdings"}
# The organisation's website in an Ashby hosted page's embedded data.
SITE_RE = re.compile(r'"publicWebsite"\s*:\s*"([^"]+)"')


def name_words(name: str) -> list[str]:
    # "Allica Bank Ltd" -> ["allica", "bank"]
    words = re.findall(r"[a-z0-9]+", name.lower())
    while words and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return words


def same_name(a: str, b: str) -> bool:
    key = "".join(name_words(a))
    return bool(key) and key == "".join(name_words(b))


def candidate_slugs(domain: str, name: str) -> list[str]:
    # The domain is registrable, so its first label is the brand: "sumup.com"
    # gives "sumup", "allica.bank" gives "allica".
    words = name_words(name)
    slugs = [domain.split(".")[0], "".join(words), "-".join(words)]
    unique = [s for s in dict.fromkeys(slugs) if s and BOARD_RE.match(s)]
    return unique[:MAX_SLUGS]


def mentions_domain(body: str, domain: str) -> bool:
    # The company's domain or a subdomain of it, as a whole host: a job URL on
    # careers.sumup.com counts, notsumup.com and sumup.com.au do not.
    pattern = rf"(?<![\w-]){re.escape(domain)}(?![\w-]|\.[a-z])"
    return re.search(pattern, body, re.I) is not None


async def get_json(url: str, **params: str) -> Any:
    # A missing board, a fetch error or a bad body all mean "not this board".
    try:
        return (await request("GET", url, params=params or None)).json()
    except (httpx.HTTPError, ValueError):
        return None


async def greenhouse_owned(slug: str, domain: str, name: str) -> bool:
    # Greenhouse names its boards, so a matching name is enough.
    board = await get_json(f"{greenhouse.BASE_URL}/{slug}")
    if not isinstance(board, dict):
        return False
    if same_name(str(board.get("name") or ""), name):
        return True
    jobs = await get_json(f"{greenhouse.BASE_URL}/{slug}/jobs", content="true")
    return bool(jobs) and mentions_domain(json.dumps(jobs), domain)


async def lever_owned(slug: str, domain: str, name: str) -> bool:
    # Lever boards carry no company name; an empty board gives no signal.
    try:
        postings = await lever.get_postings(slug)
    except (httpx.HTTPError, ValueError):
        return False
    return bool(postings) and mentions_domain(json.dumps(postings), domain)


async def ashby_site(slug: str) -> str | None:
    # The website the board's organisation gives on its hosted page, e.g.
    # "https://www.quantexa.com/". None when the page fails or names none.
    try:
        page = (await request("GET", f"{ashby.BOARD_PAGE_URL}/{slug}")).text
    except httpx.HTTPError:
        return None
    match = SITE_RE.search(page)
    return match.group(1).replace("\\/", "/") if match else None


async def final_domain(url: str) -> str | None:
    # The domain a public http(s) URL lands on after redirects, or None. Only
    # real public sites are followed, since board URLs come from third-party pages.
    if domain_from_url(url) is None or not url.lower().startswith(
        ("http://", "https://")
    ):
        return None
    try:
        response = await request("GET", url)
    except (httpx.HTTPError, httpx.InvalidURL):
        return None
    return domain_from_url(str(response.url))


async def site_check(url: str, domain: str) -> dict[str, Any]:
    # Whether a board's website belongs to the company, with what decided it.
    # It does when it is on the company's domain, redirects there
    # (marshmallow.co -> marshmallow.com), or is where the company's own domain
    # now lands after a rebrand (meetabound.com -> getabound.com). A company
    # whose domain redirects to an acquirer accepts the acquirer's board too,
    # which is where its roles now live.
    site_domain = domain_from_url(url)
    found: dict[str, Any] = {
        "site": url,
        "site_domain": site_domain,
        "company_domain": domain,
    }
    if site_domain == domain:
        return found | {"ok": True}
    site_lands_on, company_lands_on = await asyncio.gather(
        final_domain(url), final_domain(f"https://{domain}")
    )
    ok = site_lands_on == domain or (
        company_lands_on is not None
        and company_lands_on in {site_domain, site_lands_on}
    )
    return found | {
        "site_lands_on": site_lands_on,
        "company_lands_on": company_lands_on,
        "ok": ok,
    }


async def ashby_owned(slug: str, domain: str, name: str) -> bool:
    # Ashby's API names no company, and many boards never mention the domain,
    # so the hosted page's website decides. Names alone can clash: the
    # "primer" board says Primer but is primer.com, not primer.io.
    board = await get_json(f"{ashby.BASE_URL}/{slug}")
    if not isinstance(board, dict) or not board.get("jobs"):
        return False
    if site := await ashby_site(slug):
        return (await site_check(site, domain))["ok"]
    return mentions_domain(json.dumps(board), domain)


async def workable_site(slug: str) -> str | None:
    # The company website the Workable account gives, e.g. "https://withplum.com".
    try:
        account = await workable.get_account(slug)
    except (httpx.HTTPError, ValueError):
        return None
    url = account.get("url")
    return url.strip() if isinstance(url, str) and url.strip() else None


async def workable_owned(slug: str, domain: str, name: str) -> bool:
    # Like Ashby, the account's website decides, never the name: the "plum"
    # account is a smart-home company (plumlife.com), not Plum the fintech
    # (withplum.com), whose ads never mention its domain.
    try:
        jobs = await workable.get_jobs(slug)
    except (httpx.HTTPError, ValueError):
        return False
    if not jobs:
        return False
    if site := await workable_site(slug):
        return (await site_check(site, domain))["ok"]
    body = json.dumps([raw.model_dump(mode="json") for raw in jobs])
    return mentions_domain(body, domain)


async def teamtailor_feed(board: str) -> dict[str, Any] | None:
    try:
        return await teamtailor.get_feed(board)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return None


def teamtailor_is_company(feed: dict[str, Any], domain: str, name: str) -> bool:
    # The feed's title is the company name, and its roles link to the
    # company's careers site, which is usually on its own domain.
    return same_name(feed["title"], name) or mentions_domain(
        teamtailor.feed_links(feed), domain
    )


async def teamtailor_owned(slug: str, domain: str, name: str) -> bool:
    feed = await teamtailor_feed(slug)
    return bool(feed and feed["items"]) and teamtailor_is_company(feed, domain, name)


async def check_teamtailor(board: str, domain: str, name: str) -> dict[str, Any]:
    # Teamtailor career sites link other companies' Teamtailor sites (Sokin's
    # page links moto.teamtailor.com), so a link alone is not enough: the
    # board must be on the company's domain, or its feed must name the company
    # or link roles on its domain. Only a board on the company's own domain may
    # be empty.
    feed = await teamtailor_feed(board)
    if feed is None:
        return {"ok": False, "reason": "missing"}
    own_host = "." in board and domain_from_url(board) == domain
    ok = own_host or (bool(feed["items"]) and teamtailor_is_company(feed, domain, name))
    return {
        "ok": ok,
        "reason": "ok" if ok else "not_company",
        "title": feed["title"],
        "jobs": len(feed["items"]),
        "own_host": own_host,
    }


async def board_exists(provider: str, board: str) -> bool:
    # Any error means "can't use it": a 404 is a dead link, and a timeout gets
    # another chance on the next refresh.
    try:
        if provider == "greenhouse":
            await request("GET", f"{greenhouse.BASE_URL}/{board}")
        elif provider == "lever":
            await lever.get_postings(board)
        elif provider == "ashby":
            await request("GET", f"{ashby.BASE_URL}/{board}")
        elif provider == "workable":
            await workable.get_jobs(board)
        else:
            return False
    except (httpx.HTTPError, ValueError):
        return False
    return True


async def linked_board_ok(
    provider: str, board: str, domain: str, name: str = ""
) -> bool:
    # A board the company's own careers page links. That link is evidence
    # enough unless the board is gone (a stale link), its Ashby page names
    # another company's website (a subsidiary's board), or it is a Teamtailor
    # site that isn't the company's. Empty boards are fine.
    with tool_span("ats.check", f"{provider}/{board}") as span:
        found = await check_linked_board(provider, board, domain, name)
        set_tool_result(span, 1 if found["ok"] else 0, found)
    return found["ok"]


async def check_linked_board(
    provider: str, board: str, domain: str, name: str = ""
) -> dict[str, Any]:
    # The decision plus a reason for the trace: "missing" (dead link),
    # "no_site_listed" (accepted on the link alone), "ok", "site_mismatch"
    # (Ashby and Workable, whose boards give a website) or "not_company"
    # (Teamtailor).
    if provider == "teamtailor":
        return await check_teamtailor(board, domain, name)
    if not await board_exists(provider, board):
        return {"ok": False, "reason": "missing"}
    site_of = BOARD_SITES.get(provider)
    if site_of is None:
        return {"ok": True, "reason": "ok"}
    site = await site_of(board)
    if site is None:
        return {"ok": True, "reason": "no_site_listed"}
    found = await site_check(site, domain)
    return found | {"reason": "ok" if found["ok"] else "site_mismatch"}


# Providers whose boards name the company's website, checked with site_check.
BOARD_SITES: dict[str, Callable[[str], Awaitable[str | None]]] = {
    "ashby": ashby_site,
    "workable": workable_site,
}
Owned = Callable[[str, str, str], Awaitable[bool]]
PROBES: tuple[tuple[str, Owned], ...] = (
    ("greenhouse", greenhouse_owned),
    ("lever", lever_owned),
    ("ashby", ashby_owned),
    ("teamtailor", teamtailor_owned),
    ("workable", workable_owned),
)


async def probe_ats(domain: str, name: str) -> tuple[str, str] | None:
    # Returns (provider, board) for the first board that belongs to the company.
    # Every check runs at once under one deadline; the order of PROBES and slugs
    # still decides which board wins when several match.
    slugs = candidate_slugs(domain, name)
    pairs = [(provider, slug, owned) for slug in slugs for provider, owned in PROBES]
    timed_out = False
    with tool_span("ats.probe", domain) as span:
        try:
            async with asyncio.timeout(get_settings().http_check_seconds):
                owns = await asyncio.gather(
                    *(owned(slug, domain, name) for _, slug, owned in pairs)
                )
        except TimeoutError:
            logger.warning("Probing %s timed out", domain)
            timed_out = True
            owns = [False] * len(pairs)
        boards = [(provider, slug) for provider, slug, _ in pairs]
        results = list(zip(boards, owns, strict=True))
        winner = next((board for board, found in results if found), None)
        if winner is not None:
            logger.info("Probing found %s board %s", *winner)
        details = {
            "name": name,
            "slugs": slugs,
            "tried": {f"{p}/{s}": found for (p, s), found in results},
            "timed_out": timed_out,
            "found": "/".join(winner) if winner else None,
        }
        set_tool_result(span, 0 if winner is None else 1, details)
    return winner
