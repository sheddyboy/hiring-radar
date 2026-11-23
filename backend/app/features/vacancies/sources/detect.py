"""Detect which ATS boards a careers page uses, from the page URL, where it
redirects, or the ATS links and embeds in its HTML. A page that is itself a
Teamtailor career site gives its own feed. No LLM. Links can be stale or point
at a subsidiary, so refresh checks each board before using it."""

import html
import logging
import re
from urllib.parse import parse_qs, urlsplit

import httpx

from app.features.companies.schemas import BOARD_RE
from app.integrations.http import request
from app.tracing import set_tool_result, tool_span

logger = logging.getLogger(__name__)

# Careers pages often link their ATS near the footer, well past the head, so
# the whole fetched page is scanned. This only guards against huge pages.
MAX_PAGE_CHARS = 2_000_000

# Job board hosts and the provider whose API serves them.
BOARD_HOSTS = {
    "boards.greenhouse.io": "greenhouse",
    "job-boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "jobs.eu.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
}
# Teamtailor gives each company a <slug>.teamtailor.com host; these are its own.
TEAMTAILOR_SUFFIX = ".teamtailor.com"
TEAMTAILOR_OWN_HOSTS = {"app", "www"}
# Workable accounts sit at apply.workable.com/<slug>, or on an older
# <slug>.workable.com host; /j/<code> job links name no account.
WORKABLE_APPLY_HOST = "apply.workable.com"
WORKABLE_SUFFIX = ".workable.com"
WORKABLE_OWN_HOSTS = {"www", "apply", "jobs", "help", "resources", "api"}
WORKABLE_NOT_ACCOUNTS = {"j", "api", "oauth"}
DETECTED_PROVIDERS = {*BOARD_HOSTS.values(), "teamtailor", "workable"}
# Any link to those hosts in a page: hrefs, iframes, script srcs or script text.
ATS_URL_RE = re.compile(
    r"(?:https?:)?//(?:boards|job-boards)\.greenhouse\.io[^\s\"'<>\\)]*"
    r"|(?:https?:)?//jobs\.(?:eu\.)?lever\.co[^\s\"'<>\\)]*"
    r"|(?:https?:)?//jobs\.ashbyhq\.com[^\s\"'<>\\)]*"
    r"|(?:https?:)?//[a-z0-9-]+\.teamtailor\.com[^\s\"'<>\\)]*"
    r"|(?:https?:)?//[a-z0-9-]+\.workable\.com[^\s\"'<>\\)]*",
    re.I,
)
# A Teamtailor career site loads its assets from this CDN and links its feed.
TEAMTAILOR_CDN = "teamtailor-cdn.com"
LINK_TAG_RE = re.compile(r"<link\b[^>]*>", re.I)
HREF_RE = re.compile(r"""\bhref\s*=\s*["']([^"']+)["']""", re.I)


# Hiring platforms a careers page can run on that refresh cannot read yet. Seen
# only so a trace can say why no board was found; never used as a source.
UNSUPPORTED_HOSTS = {
    "personio": ("personio.de", "personio.com"),
    "smartrecruiters": ("smartrecruiters.com",),
    "recruitee": ("recruitee.com",),
    "workday": ("myworkdayjobs.com", "myworkdaysite.com"),
    "pinpoint": ("pinpointhq.com",),
    "bamboohr": ("bamboohr.com",),
    "breezy": ("breezy.hr",),
    "jobvite": ("jobvite.com",),
    "icims": ("icims.com",),
    "rippling": ("ats.rippling.com",),
    "comeet": ("comeet.com", "comeet.co"),
}
URL_HOST_RE = re.compile(r"(?:https?:)?//([a-z0-9.-]+)", re.I)


def unsupported_platforms(page: str) -> list[str]:
    # Unsupported platforms the page loads or links, by host, in a fixed order.
    hosts = {host.lower() for host in URL_HOST_RE.findall(page[:MAX_PAGE_CHARS])}
    return [
        name
        for name, suffixes in UNSUPPORTED_HOSTS.items()
        if any(h == s or h.endswith(f".{s}") for h in hosts for s in suffixes)
    ]


def teamtailor_slug(host: str) -> str | None:
    # "sokin.teamtailor.com" -> "sokin"; Teamtailor's own hosts are no board.
    if not host.endswith(TEAMTAILOR_SUFFIX):
        return None
    slug = host.removesuffix(TEAMTAILOR_SUFFIX)
    if "." in slug or slug in TEAMTAILOR_OWN_HOSTS or not BOARD_RE.match(slug):
        return None
    return slug


def workable_slug(host: str, path: str) -> str | None:
    # apply.workable.com/withplum/... or withplum.workable.com -> "withplum".
    if host == WORKABLE_APPLY_HOST:
        segments = [s for s in path.split("/") if s]
        slug = segments[0].lower() if segments else ""
        if slug in WORKABLE_NOT_ACCOUNTS:
            return None
    elif host.endswith(WORKABLE_SUFFIX):
        slug = host.removesuffix(WORKABLE_SUFFIX)
        if "." in slug or slug in WORKABLE_OWN_HOSTS:
            return None
    else:
        return None
    return slug if BOARD_RE.match(slug) else None


def detect_from_url(url: str) -> tuple[str, str] | None:
    # Returns (provider, board), e.g. ("lever", "acme"), or None.
    parts = urlsplit(url if "//" in url else f"https://{url}")
    host = (parts.hostname or "").lower()
    if slug := teamtailor_slug(host):
        return ("teamtailor", slug)
    if slug := workable_slug(host, parts.path):
        return ("workable", slug)
    provider = BOARD_HOSTS.get(host)
    if provider is None:
        return None
    segments = [s for s in parts.path.split("/") if s]
    if segments and segments[0] == "embed":
        # Greenhouse embeds name the board in ?for=, e.g. /embed/job_board?for=acme
        board = parse_qs(parts.query).get("for", [""])[0]
    else:
        board = segments[0] if segments else ""
    return (provider, board) if BOARD_RE.match(board) else None


def teamtailor_board(page: str) -> tuple[str, str] | None:
    # A Teamtailor career site on the company's own domain names no slug, but
    # links its jobs feed: ("teamtailor", "careers.sokin.com").
    if TEAMTAILOR_CDN not in page[:MAX_PAGE_CHARS]:
        return None
    for tag in LINK_TAG_RE.findall(page[:MAX_PAGE_CHARS]):
        href = HREF_RE.search(tag)
        if "application/rss+xml" not in tag.lower() or href is None:
            continue
        parts = urlsplit(html.unescape(href.group(1)))
        host = (parts.hostname or "").lower()
        if parts.path.endswith("/jobs.rss") and BOARD_RE.match(host):
            return ("teamtailor", teamtailor_slug(host) or host)
    return None


def boards_from_html(page: str) -> list[tuple[str, str]]:
    # Every board the page links, once each, in page order. A page can link
    # more than one, such as a subsidiary's board before the company's own.
    boards: dict[tuple[str, str], None] = {}
    for match in ATS_URL_RE.findall(page[:MAX_PAGE_CHARS]):
        url = html.unescape(match)
        found = detect_from_url(f"https:{url}" if url.startswith("//") else url)
        if found:
            boards[found] = None
    return list(boards)


async def detect_boards(careers_url: str) -> list[tuple[str, str]]:
    # (provider, board) pairs, likeliest first; empty when none or no load.
    # A careers URL that is already an ATS board needs no fetch.
    if found := detect_from_url(careers_url):
        return [found]
    with tool_span("ats.detect", careers_url) as span:
        try:
            response = await request("GET", careers_url)
        except httpx.HTTPError as exc:
            logger.warning(
                "Careers page %s did not load: %s", careers_url, type(exc).__name__
            )
            set_tool_result(
                span, 0, {"via": "load_failed", "error": type(exc).__name__}
            )
            return []
        redirected = detect_from_url(str(response.url))
        if redirected:
            boards = [redirected]
        else:
            # The page's own feed comes first: Teamtailor sites also link
            # other companies' Teamtailor sites.
            own = teamtailor_board(response.text)
            linked = boards_from_html(response.text)
            boards = list(dict.fromkeys([own, *linked] if own else linked))
        details = {
            "boards": [f"{provider}/{board}" for provider, board in boards],
            "via": "redirect" if redirected else "html",
            "final_url": str(response.url),
        }
        if not boards:
            details["unsupported"] = unsupported_platforms(response.text)
        set_tool_result(span, len(boards), details)
    return boards
