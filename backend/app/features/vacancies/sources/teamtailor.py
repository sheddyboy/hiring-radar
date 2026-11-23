"""Teamtailor public jobs RSS feed. Every Teamtailor career site serves
/jobs.rss, both on its custom domain (careers.sokin.com) and on its Teamtailor
host (sokin.teamtailor.com), with the same items and guids. So a board is a
Teamtailor slug or a careers host. Raises on a failed fetch or a feed that is
not Teamtailor's, never returns [] for one."""

import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

from app.features.companies.domains import canonical_domain
from app.features.vacancies.sources.common import check_board, html_to_extract, job
from app.integrations.http import request
from app.tracing import set_result_count, tool_span

SOURCE = "teamtailor"
HOST_SUFFIX = "teamtailor.com"
TT = "{https://teamtailor.com/locations}"
# Every Teamtailor feed declares this namespace, even with no items.
TT_NAMESPACE = 'xmlns:tt="https://teamtailor.com/locations"'
WORKPLACE_MODELS = {
    "hybrid": "hybrid",
    "fully": "remote",
    "temporary": "remote",
    "none": "onsite",
}


def feed_url(board: str) -> str:
    # A slug ("sokin") or a careers host ("careers.sokin.com"). A host must be a
    # real public domain, so IPs and localhost are never fetched.
    board = check_board(board).lower()
    if "." not in board:
        return f"https://{board}.{HOST_SUFFIX}/jobs.rss"
    canonical_domain(board)
    return f"https://{board}/jobs.rss"


def text(element: ET.Element | None) -> str:
    return " ".join((element.text or "").split()) if element is not None else ""


def parse_feed(body: str) -> dict[str, Any]:
    # {"title": the company name, "items": [item elements]}.
    if TT_NAMESPACE not in body[:2000]:
        raise ValueError("Not a Teamtailor feed")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise ValueError("Teamtailor feed is not valid XML") from exc
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Teamtailor feed has no channel")
    return {"title": text(channel.find("title")), "items": channel.findall("item")}


async def get_feed(board: str) -> dict[str, Any]:
    response = await request("GET", feed_url(board))
    return parse_feed(response.text)


def feed_links(feed: dict[str, Any]) -> str:
    # Every item's link, for checking which domain the roles are on.
    return " ".join(item.findtext("link") or "" for item in feed["items"])


def location(item: ET.Element) -> str | None:
    # "London, United Kingdom; Medellin, Colombia", each place once.
    places: dict[str, None] = {}
    for place in item.iter(f"{TT}location"):
        parts = [text(place.find(f"{TT}city")), text(place.find(f"{TT}country"))]
        if label := ", ".join(part for part in parts if part):
            places[label] = None
    return "; ".join(places) or None


def to_job(item: ET.Element) -> dict[str, Any] | None:
    guid, url, title = (text(item.find(tag)) for tag in ("guid", "link", "title"))
    if not (guid and url and title):
        return None
    published = text(item.find("pubDate"))
    try:
        posted_at = parsedate_to_datetime(published) if published else None
    except (TypeError, ValueError):
        posted_at = None
    return job(
        source=SOURCE,
        source_job_id=guid,
        url=url,
        title=title,
        location=location(item),
        workplace_model=WORKPLACE_MODELS.get(text(item.find("remoteStatus")).lower()),
        posted_at=posted_at,
        description_extract=html_to_extract(item.findtext("description")),
    )


async def fetch_jobs(board: str) -> list[dict[str, Any]]:
    with tool_span("ats.teamtailor", board) as span:
        feed = await get_feed(board)
        jobs = [found for item in feed["items"] if (found := to_job(item))]
        set_result_count(span, len(jobs))
    return jobs
