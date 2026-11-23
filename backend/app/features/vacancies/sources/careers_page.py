"""Read JobPosting JSON-LD from a company's own careers page. Deterministic, no
LLM: page text, headings and testimonials are never read, so only roles the
employer marked up as job postings are returned. Raises on a failed fetch, like
the ATS sources, so a refresh never closes roles because a page did not load.

Not in SOURCES: it takes the careers URL and company domain, not a board."""

import html
import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin

from pydantic import TypeAdapter, ValidationError

from app.features.companies.domains import canonical_domain
from app.features.vacancies.sources.common import html_to_extract, job
from app.integrations.http import request
from app.tracing import set_tool_result, tool_span

SOURCE = "careers_page"
MAX_PAGE_CHARS = 2_000_000
LD_JSON_RE = re.compile(
    r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.I | re.S,
)
DATETIME = TypeAdapter(datetime)


def json_ld_blocks(page: str) -> list[Any]:
    blocks = []
    for raw in LD_JSON_RE.findall(page[:MAX_PAGE_CHARS]):
        try:
            blocks.append(json.loads(html.unescape(raw.strip())))
        except ValueError:
            continue
    return blocks


def is_posting(item: dict[str, Any]) -> bool:
    kind = item.get("@type")
    return kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind)


def find_postings(value: Any) -> list[dict[str, Any]]:
    # JobPostings anywhere in a block: top level, lists, @graph, ItemList
    # entries (sometimes wrapped in a ListItem's "item").
    if isinstance(value, list):
        return [p for item in value for p in find_postings(item)]
    if not isinstance(value, dict):
        return []
    if is_posting(value):
        return [value]
    found = []
    for key in ("@graph", "itemListElement", "item"):
        found += find_postings(value.get(key))
    return found


def text(value: Any, key: str = "name") -> str | None:
    # Plain text from a JSON-LD value: a string, a list of them, or an object
    # such as {"@type": "Country", "name": "GB"}.
    if isinstance(value, list):
        value = ", ".join(t for v in value if (t := text(v, key)))
    if isinstance(value, dict):
        value = value.get(key)
    if value is None or isinstance(value, (dict, list)):
        return None
    return str(value).strip() or None


def employment_type(value: Any) -> str | None:
    # "FULL_TIME" -> "Full-time", as the Ashby source writes it.
    raw = text(value)
    return raw.replace("_", "-").capitalize() if raw else None


def parse_date(value: Any) -> datetime | None:
    try:
        parsed = DATETIME.validate_python(value) if value else None
    except ValidationError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed and parsed.tzinfo is None else parsed


def location(posting: dict[str, Any]) -> str | None:
    places = posting.get("jobLocation")
    places = places if isinstance(places, list) else [places]
    names = []
    for place in places:
        address = place.get("address") if isinstance(place, dict) else None
        if isinstance(address, dict):
            parts = (
                address.get(key)
                for key in ("addressLocality", "addressRegion", "addressCountry")
            )
            name = ", ".join(t for p in parts if (t := text(p)))
        else:
            name = text(address)
        if name and name not in names:
            names.append(name)
    return "; ".join(names) or None


def on_domain(url: str, domain: str) -> bool:
    try:
        return canonical_domain(url) == domain
    except ValueError:
        return False


def to_job(posting: dict[str, Any], page_url: str, domain: str) -> dict | None:
    # None for a posting that is untitled, has expired, or links off the
    # company's own site (that would be a board we should read directly).
    title = text(posting.get("title"))
    url = urljoin(page_url, text(posting.get("url")) or "")
    if not title or url == page_url or not on_domain(url, domain):
        return None
    closes = parse_date(posting.get("validThrough"))
    if closes and closes < datetime.now(UTC):
        return None
    remote = text(posting.get("jobLocationType")) == "TELECOMMUTE"
    return job(
        source=SOURCE,
        source_job_id=text(posting.get("identifier"), "value") or url,
        url=url,
        title=title,
        location=location(posting),
        workplace_model="remote" if remote else None,
        employment_type=employment_type(posting.get("employmentType")),
        posted_at=parse_date(posting.get("datePosted")),
        closes_at=closes,
        description_extract=html_to_extract(text(posting.get("description"))),
    )


def parse_job_postings(page: str, page_url: str, domain: str) -> list[dict]:
    jobs = []
    for block in json_ld_blocks(page):
        for posting in find_postings(block):
            if found := to_job(posting, page_url, domain):
                jobs.append(found)
    return jobs


async def fetch_jobs(careers_url: str, domain: str) -> list[dict[str, Any]]:
    with tool_span("ats.careers_page", careers_url) as span:
        response = await request("GET", careers_url)
        jobs = parse_job_postings(response.text, str(response.url), domain)
        details = {
            "final_url": str(response.url),
            "json_ld_blocks": len(json_ld_blocks(response.text)),
        }
        set_tool_result(span, len(jobs), details)
    return jobs
