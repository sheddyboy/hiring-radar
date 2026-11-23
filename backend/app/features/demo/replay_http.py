"""Outbound HTTP in demo replay mode: answers built from data.json, no network.

http.get_http_client() routes every request here when DEMO_MODE=replay. ATS
feeds list the seeded roles plus the replay's new ones; Exa news search and
research come from the replay section; Exa reports no cost. Anything else is a
404 and a "demo replay miss" log line.
"""

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

import httpx

from app.config import get_settings
from app.features.demo.build import ats_job, load_data
from app.features.demo.feeds import board_body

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
    companies = [c | {"index": i} for i, c in enumerate(load_data()["companies"])]
    return load_data() | {"companies": companies}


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


def handle(request: httpx.Request) -> httpx.Response:
    if request.url.host == httpx.URL(get_settings().exa_base_url).host:
        return exa(request)
    return ats_feed(request) or miss(request)


def replay_client() -> httpx.AsyncClient:
    transport = httpx.MockTransport(handle)
    return httpx.AsyncClient(transport=transport, follow_redirects=True)
