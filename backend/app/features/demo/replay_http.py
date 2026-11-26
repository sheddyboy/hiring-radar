"""Outbound HTTP in demo replay mode: answers built from data.json, no network.

http.get_http_client() routes every request here when DEMO_MODE=replay. ATS
feeds list the seeded roles plus the replay's new ones; Exa news search and
research come from the replay section; Exa Websets (discovery, its preview and
enrichment imports) from replay_websets; each demo company's own pages from
sites. Exa reports no cost. Anything else is a 404 and a "demo replay miss"
log line.
"""

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

import httpx

from app.config import get_settings
from app.features.demo import replay_websets
from app.features.demo.build import ats_job, load_data
from app.features.demo.feeds import board_body
from app.features.demo.sites import site_page
from app.integrations.companies_house import BASE_URL as COMPANIES_HOUSE

logger = logging.getLogger(__name__)

NO_COST = {"total": 0.0}
# (host pattern, path pattern, provider) for each ATS feed; group 1 is the board.
ATS_ROUTES = (
    (r"boards-api\.greenhouse\.io", r"/v1/boards/([^/]+)/jobs", "greenhouse"),
    (r"api(\.eu)?\.lever\.co", r"/v0/postings/([^/]+)", "lever"),
    (r"api\.ashbyhq\.com", r"/posting-api/job-board/([^/]+)", "ashby"),
    (r"apply\.workable\.com", r"/api/v1/widget/accounts/([^/]+)", "workable"),
)


@lru_cache
def data() -> dict[str, Any]:
    # Seeded companies, then the discover-only ones (never seeded, only found
    # by a replayed discovery run), numbered together so job ids stay unique.
    raw = load_data()
    every = raw["companies"] + raw.get("discoverable", [])
    companies = [c | {"index": i} for i, c in enumerate(every)]
    return raw | {"companies": companies}


def company_by(field: str, value: str) -> dict[str, Any] | None:
    return next((c for c in data()["companies"] if c[field] == value), None)


def ago(days: float) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


def refresh_change(c: dict[str, Any]) -> dict[str, Any]:
    # The replay's {"close", "new"} for this company, or {}.
    changes = data()["replay"]["refresh"]
    return next((r for r in changes if r["company"] == c["key"]), {})


def feed_jobs(c: dict[str, Any]) -> list[dict[str, Any]]:
    # The roles the company's board lists now: seeded open ATS roles, minus the
    # replay's closes, plus its new roles numbered after the seeded ones.
    change = refresh_change(c)
    gone = set(change.get("close", []))
    jobs = [
        ats_job(c, v, n, ago)
        for n, v in enumerate(c["vacancies"])
        if v.get("source") != "search"
        and v["status"] != "closed"
        and v["title"] not in gone
    ]
    start = len(c["vacancies"])
    jobs += [ats_job(c, v, start + k, ago) for k, v in enumerate(change.get("new", []))]
    return jobs


def respond(status: int, body: Any, content_type: str = "application/json"):
    text = body if isinstance(body, str) else json.dumps(body)
    return httpx.Response(status, text=text, headers={"content-type": content_type})


def miss(request: httpx.Request) -> httpx.Response:
    logger.warning("demo replay miss: %s %s", request.method, request.url)
    return respond(404, {"error": "not recorded in demo mode"})


def ats_feed(request: httpx.Request) -> httpx.Response | None:
    host, path = request.url.host, request.url.path
    if host.endswith(".teamtailor.com") and path == "/jobs.rss":
        board, provider = host.split(".")[0], "teamtailor"
    else:
        found = next(
            (
                (m.group(1), provider)
                for h, p, provider in ATS_ROUTES
                if re.fullmatch(h, host) and (m := re.fullmatch(p, path))
            ),
            None,
        )
        if found is None:
            return None
        board, provider = found
    c = company_by("key", board)
    if c is None or c["ats"] != provider:
        return respond(404, {"error": "board not found"})
    body = board_body(provider, c["name"], feed_jobs(c))
    kind = "application/rss+xml" if provider == "teamtailor" else "application/json"
    return respond(200, body, kind)


# Board details a careers link is checked against (vacancies/sources/probe):
# (host, path pattern, provider); group 1 is the board.
BOARD_INFO_ROUTES = (
    ("boards-api.greenhouse.io", r"/v1/boards/([^/]+)", "greenhouse"),
    ("jobs.ashbyhq.com", r"/([^/]+)", "ashby"),
    ("apply.workable.com", r"/api/v1/accounts/([^/]+)", "workable"),
)


def board_info(request: httpx.Request) -> httpx.Response | None:
    # A board's name and website, for boards found on a demo careers page.
    # The probe guesses slugs, so an unknown board is a quiet 404, not a miss.
    for host, pattern, provider in BOARD_INFO_ROUTES:
        match = re.fullmatch(pattern, request.url.path)
        if request.url.host != host or not match:
            continue
        c = company_by("key", match.group(1))
        if c is None or c["ats"] != provider:
            return respond(404, {"error": "board not found"})
        site = f"https://{c['domain']}/"
        if provider == "ashby":
            page = f'<script>window.__appData = {{"publicWebsite":"{site}"}}</script>'
            return respond(200, page, "text/html")
        return respond(200, {"name": c["name"], "url": site})
    return None


def news_results(body: dict[str, Any]) -> list[dict[str, Any]]:
    # Articles for the one company whose domain the query names.
    query = body.get("query", "")
    results = []
    for item in data()["replay"]["news"]:
        c = company_by("key", item["company"])
        if c and c["domain"] in query:
            url = f"https://{item['site']}/{item['company']}-{item['kind']}"
            results.append(
                {
                    "id": url,
                    "url": url,
                    "title": item["title"],
                    "publishedDate": ago(item["days"]).isoformat(),
                    "highlights": [item["text"]],
                }
            )
    return results


def grounding(notes: dict[str, Any]) -> list[dict[str, Any]]:
    fields = ("funding", "recent_developments", "leadership_changes", "hiring_signals")
    return [
        {"field": f, "citations": [{"url": i["url"]} for i in notes[f]]}
        for f in fields
        if notes.get(f)
    ]


def research_run(run_id: str) -> dict[str, Any]:
    # "demo-<company key>"; a company with no recorded note gets the fallback.
    key = run_id.removeprefix("demo-")
    recorded = {r["company"]: r["notes"] for r in data()["replay"]["research"]}
    notes = recorded.get(key, data()["replay"]["research_fallback"])
    return {
        "id": run_id,
        "object": "agent_run",
        "status": "completed",
        "stopReason": "schema_satisfied",
        "output": {"text": "", "structured": notes, "grounding": grounding(notes)},
        "usage": {"searches": 0},
        "costDollars": NO_COST,
    }


def exa(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.startswith(replay_websets.WEBSETS):
        return replay_websets.handle(request, data()["companies"])
    body = json.loads(request.content or b"{}")
    if request.method == "POST" and path == "/search":
        found = news_results(body) if body.get("category") == "news" else []
        return respond(200, {"results": found, "costDollars": NO_COST})
    if request.method == "POST" and path == "/agent/runs":
        query = body.get("query", "")
        c = next((c for c in data()["companies"] if c["domain"] in query), None)
        run_id = f"demo-{c['key'] if c else 'unknown'}"
        return respond(200, {"id": run_id, "status": "running"})
    if request.method == "GET" and path.startswith("/agent/runs/"):
        return respond(200, research_run(path.rsplit("/", 1)[1]))
    return miss(request)


def company_site(request: httpx.Request) -> httpx.Response | None:
    # A demo company's own pages on its .example domain; None for other hosts.
    c = company_by("domain", request.url.host.removeprefix("www."))
    if c is None:
        return None
    html = site_page(c, request.url.path)
    if html is None:
        # A page the site lacks (/contact, /legal...) is a normal 404, not a miss.
        return respond(404, "Not found", "text/html")
    return respond(200, html, "text/html; charset=utf-8")


def companies_house(request: httpx.Request) -> httpx.Response | None:
    # Demo companies are fictional: the register knows none of them.
    if request.url.host != httpx.URL(COMPANIES_HOUSE).host:
        return None
    if request.url.path == "/search/companies":
        return respond(200, {"items": []})
    return respond(404, {"errors": [{"error": "company-profile-not-found"}]})


def handle(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    if host == httpx.URL(get_settings().exa_base_url).host:
        return exa(request)
    if host == replay_websets.UPLOAD_HOST:
        return replay_websets.upload(request)
    return (
        ats_feed(request)
        or board_info(request)
        or company_site(request)
        or companies_house(request)
        or miss(request)
    )


def replay_client() -> httpx.AsyncClient:
    transport = httpx.MockTransport(handle)
    return httpx.AsyncClient(transport=transport, follow_redirects=True)
