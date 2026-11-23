"""What a company's own website says about it. The website is the one thing we
trust about a company, so its LinkedIn page and UK company number are taken
from its pages, never guessed from the name.

Polite fetching: plain GETs with the shared client, a short deadline per page,
at most a few pages per company."""

import asyncio
import html
import logging
import re
from collections.abc import Sequence
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from app.config import get_settings
from app.features.companies.domains import domain_from_url
from app.features.companies.names import normalise_name
from app.features.companies.schemas import MAX_EXTRACT
from app.features.vacancies.sources.careers_link import careers_link
from app.integrations import companies_house
from app.integrations.companies_house import CompanyProfile
from app.integrations.http import request
from app.tracing import set_output, set_result_count, tool_span

logger = logging.getLogger(__name__)

# Footers sit at the end of the page, so keep more than the head.
MAX_HTML_CHARS = 2_000_000
MAX_HEAD_CHARS = 200_000
MAX_TITLE = 300
# Pages that often carry the footer details when the homepage does not.
EXTRA_PAGES = ("/contact", "/about", "/about-us", "/legal")
# Tried in order when the homepage links no careers page.
CAREERS_PAGES = ("/careers", "/jobs")
MAX_EXTRA_PAGES = 2
MAX_NUMBERS = 3

TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
META_RE = re.compile(r"<meta\b[^>]*>", re.I)
ATTR_RE = re.compile(r"""([a-z:-]+)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""", re.I)
DESCRIPTION_NAMES = ("description", "og:description")
# Any LinkedIn company URL in the page: links, and also page data such as
# JSON-LD "sameAs", where some sites keep their social profiles.
LINKEDIN_IN_PAGE_RE = re.compile(
    r"https?:(?://|\\/\\/)(?:[a-z]{2,3}\.|www\.)?linkedin\.com(?:/|\\/)company(?:/|\\/)"
    r"[A-Za-z0-9_%.-]+",
    re.I,
)
LINKEDIN_RE = re.compile(
    r"^https?://(?:[a-z]{2,3}\.|www\.)?linkedin\.com/company/([A-Za-z0-9_%.-]+)/?(?:[?#].*)?$",
    re.I,
)
# Comments, scripts and styles go whole; other tags become spaces.
TAG_RE = re.compile(r"<!--.*?-->|<(script|style)\b.*?</\1>|<[^>]+>", re.I | re.S)
NUMBER = r"((?:SC|NI|OC|SO|NC|SL|R0)\s?\d{6}|\d{7,8})(?![\d/])"
# A registration number follows wording like "company no." or "registered in
# England and Wales". Regulator, VAT and charity numbers are skipped.
NUMBER_RES = (
    re.compile(
        r"\b(?:company|registration|registered)\b(?P<gap>[^.]{0,60}?)"
        r"\b(?:no|number|num)\b\.?[\s:#.]*" + NUMBER,
        re.I,
    ),
    re.compile(
        r"\bregistered in (?:england|scotland|wales|northern ireland)"
        r"(?P<gap>[^.]{0,60}?)" + NUMBER,
        re.I,
    ),
)
CONTENT_RES = tuple(
    re.compile(rf"<{tag}\b[^>]*>(.*?)</{tag}>", re.I | re.S)
    for tag in ("main", "article", "body")
)
LEGAL_SUFFIX = r"(?:Limited|Ltd\.?|LLP|PLC|plc)"
LEGAL_ENTITY = r"([A-Z][\w&'.-]*(?:\s+[\w&'.-]+){0,6}?\s+" + LEGAL_SUFFIX + r")(?!\w)"
LEGAL_RES = (
    re.compile(r"\btrading (?:name|style) of\s+" + LEGAL_ENTITY, re.I),
    re.compile(
        r"(?:©|\((?i:c)\)|\b(?i:copyright)\b)\s*(?:\d{4}(?:\s*[-–]\s*\d{4})?)?\s*,?\s*"
        + LEGAL_ENTITY
    ),
)
MAX_LEGAL = 3
MIN_LEGAL_CHARS = 4
NOT_COMPANY_RE = re.compile(r"reference|\bfrn\b|\bfca\b|\bvat\b|charity|licen", re.I)


def clean_text(value: str, limit: int) -> str:
    return " ".join(html.unescape(value).split())[:limit]


def meta_description(page: str) -> str:
    for tag in META_RE.findall(page):
        attrs = {k.lower(): v.strip("\"'") for k, v in ATTR_RE.findall(tag)}
        name = (attrs.get("name") or attrs.get("property") or "").lower()
        if name in DESCRIPTION_NAMES and attrs.get("content"):
            return attrs["content"]
    return ""


def parse_head(page: str) -> dict[str, str]:
    page = page[:MAX_HEAD_CHARS]
    title = TITLE_RE.search(page)
    return {
        "title": clean_text(title.group(1), MAX_TITLE) if title else "",
        "description": clean_text(meta_description(page), MAX_EXTRACT),
    }


def page_extract(page: str, domain: str) -> str:
    # Title and meta description: the short website evidence for a company.
    head = parse_head(page)
    parts = [part for part in (head["title"], head["description"]) if part]
    return (". ".join(parts) or domain)[:MAX_EXTRACT]


async def fetch_page(url: str) -> dict[str, str] | None:
    # Returns {url, html} with the final URL after redirects, or None.
    with tool_span("website.fetch", url) as span:
        try:
            # One deadline for all attempts: a site this slow counts as not loading.
            async with asyncio.timeout(get_settings().http_check_seconds):
                response = await request("GET", url)
        except (httpx.HTTPError, TimeoutError) as exc:
            # Info, not warning: missing /about or /contact pages are normal.
            logger.info("Page %s did not load: %s", url, type(exc).__name__)
            set_result_count(span, 0)
            set_output(span, f"did not load: {type(exc).__name__}")
            return None
        page = response.text[:MAX_HTML_CHARS]
        # Pages built in the browser arrive as a near-empty shell; the text
        # length makes that visible in the trace.
        chars = len(page_text(page))
        span.set_attribute("page.text_chars", chars)
        set_result_count(span, 1)
        set_output(span, f"{response.url} ({chars} chars of text)")
    return {"url": str(response.url), "html": page}


def page_key(url: str) -> str:
    # One key per page: "https://www.acme.com/" and "https://acme.com" match.
    parts = urlsplit(url.lower())
    host = parts.netloc.removeprefix("www.")
    return f"{host}{parts.path.rstrip('/')}?{parts.query}"


def company_page_url(url: str) -> str | None:
    # Only a company page itself; /in/, /jobs/, /posts/ and subpages fail.
    match = LINKEDIN_RE.match(html.unescape(url).strip())
    if match is None:
        return None
    return f"https://www.linkedin.com/company/{match.group(1)}"


def linkedin_links(page: str) -> list[str]:
    links: dict[str, None] = {}
    for found in LINKEDIN_IN_PAGE_RE.findall(page):
        url = company_page_url(found.replace("\\/", "/").rstrip("."))
        if url:
            links.setdefault(url, None)
    return list(links)


def compact(value: str) -> str:
    return normalise_name(value).replace(" ", "")


def domain_label(domain: str) -> str:
    # "payzilch.com" -> "payzilch", "allica.bank" -> "allica"
    return compact(domain.split(".")[0])


def pick_linkedin(links: list[str], name: str, domain: str) -> str | None:
    # Prefer the page whose slug matches the company; sites sometimes also
    # link a parent, a product or an old page.
    wanted = {compact(name), domain_label(domain)} - {""}
    for link in links:
        # The slug is compared as written: "acme-group" is not "acme".
        slug = re.sub(r"[^a-z0-9]", "", link.rsplit("/", 1)[-1].lower())
        if slug in wanted:
            return link
    return links[0] if links else None


def page_text(page: str) -> str:
    # Tags become spaces, so a number split across tags still reads as one.
    return " ".join(html.unescape(TAG_RE.sub(" ", page)).split())


def main_text(page: str, limit: int) -> str:
    # The page's own content: <main> or <article> when the page marks it,
    # which leaves out navigation and footers; else the <body>.
    for pattern in CONTENT_RES:
        block = pattern.search(page)
        if block:
            return page_text(block.group(1))[:limit]
    return page_text(page)[:limit]


def legal_names(page: str) -> list[str]:
    # Only wording where the site names its own legal entity: "a trading name
    # of X Limited" and "(c) 2026 X Limited". Never any "X Limited" near a
    # number, which may be a payment provider or a parent.
    found: dict[str, None] = {}
    text = page_text(page)
    for pattern in LEGAL_RES:
        for match in pattern.finditer(text):
            entity = " ".join(match.group(1).split()).rstrip(".")
            if len(compact(entity)) >= MIN_LEGAL_CHARS:
                found.setdefault(entity, None)
    return list(found)[:MAX_LEGAL]


def company_numbers(page: str) -> list[str]:
    found: dict[str, None] = {}
    text = page_text(page)
    for pattern in NUMBER_RES:
        for match in pattern.finditer(text):
            if NOT_COMPANY_RE.search(match.group("gap")):
                continue
            number = match.group(2).replace(" ", "").upper()
            if number.isdigit():
                number = number.zfill(8)
            found.setdefault(number, None)
    return list(found)[:MAX_NUMBERS]


def new_facts(home: dict[str, str], domain: str) -> dict[str, Any]:
    return {
        "home": {"url": home["url"], "extract": page_extract(home["html"], domain)},
        "pages": [home["url"]],
        "linkedin_links": [],
        "linkedin_page_url": None,
        "numbers": [],
        "number_page_url": None,
        "legal_names": [],
        "careers_url": None,
    }


def read_page(
    facts: dict[str, Any], page: dict[str, str], need_linkedin: bool, need_number: bool
) -> None:
    # The first page with LinkedIn links, numbers or a careers link wins for
    # each; legal names are gathered from every page read.
    if not facts["careers_url"]:
        facts["careers_url"] = careers_link(page["html"], page["url"])
    if need_linkedin and not facts["linkedin_links"]:
        links = linkedin_links(page["html"])
        if links:
            facts["linkedin_links"] = links
            facts["linkedin_page_url"] = page["url"]
    if need_number and not facts["numbers"]:
        numbers = company_numbers(page["html"])
        if numbers:
            facts["numbers"] = numbers
            facts["number_page_url"] = page["url"]
    for legal in legal_names(page["html"]):
        if legal not in facts["legal_names"] and len(facts["legal_names"]) < MAX_LEGAL:
            facts["legal_names"].append(legal)


def same_site(page: dict[str, str], home_url: str) -> bool:
    # A redirect off the company's site (e.g. to a login host) is not theirs.
    return domain_from_url(page["url"]) == domain_from_url(home_url)


async def find_site_facts(
    domain: str, need_linkedin: bool = True, need_number: bool = True
) -> dict[str, Any] | None:
    # The homepage, plus up to two likely pages when it lacks what we need.
    # None when the homepage does not load. The cheap path, used by discovery.
    home = await fetch_page(f"https://{domain}")
    if home is None:
        return None
    facts = new_facts(home, domain)

    def missing() -> bool:
        return (need_linkedin and not facts["linkedin_links"]) or (
            need_number and not facts["numbers"]
        )

    read_page(facts, home, need_linkedin, need_number)
    tried = 0
    for path in EXTRA_PAGES:
        if not missing() or tried >= MAX_EXTRA_PAGES:
            break
        tried += 1
        page = await fetch_page(urljoin(home["url"], path))
        if page and same_site(page, home["url"]):
            facts["pages"].append(page["url"])
            read_page(facts, page, need_linkedin, need_number)
    return facts


async def find_careers_url(domain: str) -> str | None:
    # The careers page the homepage links, else /careers or /jobs when one
    # loads on the company's own site. None when the site shows neither.
    with tool_span("careers.find", domain) as span:
        found = None
        home = await fetch_page(f"https://{domain}")
        if home is not None:
            found = careers_link(home["html"], home["url"])
            for path in CAREERS_PAGES:
                if found:
                    break
                page = await fetch_page(urljoin(home["url"], path))
                # A path that redirects back home is not a careers page.
                home_again = page and page_key(page["url"]) == page_key(home["url"])
                if page and same_site(page, home["url"]) and not home_again:
                    found = page["url"]
        set_result_count(span, int(found is not None))
        set_output(span, found or "none")
    return found


def names_match(
    profile: CompanyProfile, name: str, domain: str, legal: Sequence[str] = ()
) -> str | None:
    # "brand" when the registered name contains the company name or domain
    # label, "legal name" when it is a legal name the site printed, else None.
    registered = compact(profile.company_name)
    parts = (compact(name), domain_label(domain))
    if any(part and part in registered for part in parts):
        return "brand"
    if registered and any(compact(entity) == registered for entity in legal):
        return "legal name"
    return None


async def verified_company_number(
    numbers: list[str], name: str, domain: str, legal: Sequence[str] = ()
) -> tuple[CompanyProfile | None, dict[str, str]]:
    # The first number on the site that Companies House knows as an active
    # company with a matching name. Returns (profile, outcome per number).
    outcomes: dict[str, str] = {}
    for number in numbers:
        try:
            profile = await companies_house.get_company(number)
        except httpx.HTTPError as exc:
            logger.warning("Companies House lookup failed: %s", type(exc).__name__)
            outcomes[number] = "lookup_failed"
            continue
        if profile is None:
            outcomes[number] = "not_found"
            continue
        if profile.company_status not in (None, "active"):
            outcomes[number] = profile.company_status or "inactive"
            continue
        match = names_match(profile, name, domain, legal)
        if match is None:
            outcomes[number] = f"name_mismatch: {profile.company_name}"
            continue
        outcomes[number] = "verified" if match == "brand" else "verified (legal name)"
        return profile, outcomes
    return None, outcomes


def registry_evidence(profile: CompanyProfile, page_url: str) -> dict[str, Any]:
    # Companies House evidence for a number the company's own site printed.
    parts = [profile.company_name, f"company number {profile.company_number}"]
    if profile.date_of_creation:
        parts.append(f"incorporated {profile.date_of_creation}")
    parts.append(f"number shown on {page_url}")
    return {
        "source_url": companies_house.PAGE_URL + profile.company_number,
        "source_type": "companies_house",
        "extract": ", ".join(parts),
        "published_at": None,
    }
