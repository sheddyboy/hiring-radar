"""Exa Websets: create, search, wait for a search and list its items.

A Webset search runs for minutes. wait_for_search() polls the webset (which
carries every search's status, progress and cost) and records each poll as an
event on one exa.search.wait span, so a run's trace stays readable.
"""

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app.config import get_settings
from app.integrations.exa.client import WEBSETS, cost_of, exa_request
from app.tracing import set_json_output, tool_span

ITEMS_PAGE = 100
DONE = {"completed", "canceled"}
QUEUED = {"created", "pending"}
# After a cancel, how long to let found items' enrichments finish.
CANCEL_GRACE_SECONDS = 300
# Large or personal fields Exa puts on items that we never keep or trace:
# the page text and the logo (a LinkedIn media URL).
DROPPED_PROPERTIES = ("content",)
DROPPED_COMPANY_FIELDS = ("logoUrl",)

Progress = Callable[[dict[str, Any]], Awaitable[None]]
# Given the search on each poll, returns why to stop it now, or None.
StopCheck = Callable[[dict[str, Any]], str | None]


def poll_seconds() -> float:
    # Replayed searches (demo) finish in a few polls; real ones take minutes.
    settings = get_settings()
    if settings.demo_mode == "replay":
        return settings.demo_poll_seconds
    return settings.exa_poll_seconds


def search_label(body: dict[str, Any]) -> str:
    search = body.get("search", body)
    return json.dumps(
        {
            "query": search.get("query"),
            "count": search.get("count"),
            "criteria": [c.get("description") for c in search.get("criteria", [])],
        }
    )


async def create_webset(body: dict[str, Any]) -> dict[str, Any]:
    # Exa answers 409 when a webset with this externalId already exists.
    return await exa_request(
        "POST",
        f"{WEBSETS}/websets",
        "exa.webset.create",
        body=body,
        input_value=search_label(body),
        attributes={"exa.external_id": str(body.get("externalId") or "")},
    )


async def create_search(webset_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await exa_request(
        "POST",
        f"{WEBSETS}/websets/{webset_id}/searches",
        "exa.webset.search",
        body=body,
        input_value=search_label(body),
        attributes={"exa.webset_id": webset_id},
    )


async def preview(search: dict[str, Any]) -> dict[str, Any]:
    # How Exa reads a query (entity, its own criteria) and up to 10 sample
    # items, without creating a webset. Synchronous. Exa answers 422 when it
    # cannot detect an entity or criteria from the query.
    return await exa_request(
        "POST",
        f"{WEBSETS}/websets/preview",
        "exa.webset.preview",
        body={"search": search},
        params={"search": "true"},
        input_value=search_label(search),
    )


async def get_webset(webset_id: str, traced: bool = True) -> dict[str, Any]:
    return await exa_request(
        "GET",
        f"{WEBSETS}/websets/{webset_id}",
        "exa.webset.get" if traced else None,
        attributes={"exa.webset_id": webset_id},
    )


async def cancel_search(webset_id: str, search_id: str) -> dict[str, Any]:
    return await exa_request(
        "POST",
        f"{WEBSETS}/websets/{webset_id}/searches/{search_id}/cancel",
        "exa.webset.search.cancel",
        attributes={"exa.webset_id": webset_id, "exa.search_id": search_id},
    )


def find_search(webset: dict[str, Any], search_id: str) -> dict[str, Any] | None:
    return next((s for s in webset.get("searches") or [] if s["id"] == search_id), None)


def slim_item(item: dict[str, Any]) -> dict[str, Any]:
    raw = item.get("properties") or {}
    properties = {k: v for k, v in raw.items() if k not in DROPPED_PROPERTIES}
    company = properties.get("company")
    if isinstance(company, dict):
        properties["company"] = {
            k: v for k, v in company.items() if k not in DROPPED_COMPANY_FIELDS
        }
    return {**item, "properties": properties}


async def fetch_items(
    webset_id: str, source_id: str | None
) -> tuple[list[dict[str, Any]], int]:
    items: list[dict[str, Any]] = []
    pages = 0
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"limit": ITEMS_PAGE}
        if source_id:
            params["sourceId"] = source_id
        if cursor:
            params["cursor"] = cursor
        page = await exa_request(
            "GET", f"{WEBSETS}/websets/{webset_id}/items", None, params=params
        )
        pages += 1
        items.extend(slim_item(i) for i in page.get("data") or [])
        cursor = page.get("nextCursor")
        if not page.get("hasMore") or not cursor:
            return items, pages


async def list_items(
    webset_id: str, source_id: str | None = None, traced: bool = True
) -> list[dict[str, Any]]:
    # Every item of the webset, or of one search (source_id), all pages.
    # traced False for progress polls, which would otherwise add a span each.
    if not traced:
        return (await fetch_items(webset_id, source_id))[0]
    with tool_span("exa.items.list", source_id or webset_id) as span:
        span.set_attribute("exa.webset_id", webset_id)
        if source_id:
            span.set_attribute("exa.search_id", source_id)
        items, pages = await fetch_items(webset_id, source_id)
        span.set_attribute("result_count", len(items))
        set_json_output(span, {"pages": pages, "items": len(items)})
    return items


def progress_of(search: dict[str, Any]) -> dict[str, int]:
    progress = search.get("progress") or {}
    return {
        "found": progress.get("found", 0),
        "analyzed": progress.get("analyzed", 0),
        "completion": progress.get("completion", 0),
    }


def overdue(
    search: dict[str, Any], started: float, running_since: float | None, now: float
) -> bool:
    # Queue time and running time are limited separately: the account runs
    # one Websets operation at a time, so a search may wait its turn.
    settings = get_settings()
    if running_since is None:
        return now - started > settings.exa_queue_wait_seconds
    return now - running_since > settings.exa_max_wait_seconds


async def wait_for_search(
    webset_id: str,
    search_id: str,
    on_progress: Progress | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    stop_when: StopCheck | None = None,
) -> dict[str, Any]:
    # Returns {"search", "webset", "stopped"}: stopped is None, "timeout" or
    # the reason stop_when gave (e.g. a spend cap). Done when the search has
    # finished and the webset is idle, so enrichments are final too. A stopped
    # search is cancelled and keeps what it found; the wait then lets the
    # found items' enrichments finish, for at most CANCEL_GRACE_SECONDS.
    started = time.monotonic()
    running_since: float | None = None
    stopped: str | None = None
    stopped_at = 0.0
    polls = 0
    with tool_span("exa.search.wait", search_id) as span:
        span.set_attribute("exa.webset_id", webset_id)
        span.set_attribute("exa.search_id", search_id)
        while True:
            webset = await get_webset(webset_id, traced=False)
            search = find_search(webset, search_id)
            if search is None:
                raise RuntimeError(f"Exa search {search_id} not in webset {webset_id}")
            polls += 1
            now = time.monotonic()
            if running_since is None and search["status"] not in QUEUED:
                running_since = now
            span.add_event(
                "poll",
                {
                    "search_status": search["status"],
                    "webset_status": webset["status"],
                    **progress_of(search),
                },
            )
            if on_progress is not None:
                await on_progress(search)
            if search["status"] in DONE and webset["status"] == "idle":
                break
            if stopped is None:
                reason = stop_when(search) if stop_when else None
                if reason is None and overdue(search, started, running_since, now):
                    reason = "timeout"
                if reason is not None:
                    stopped, stopped_at = reason, now
                    span.add_event("stop", {"reason": reason})
                    if search["status"] not in DONE:
                        await cancel_search(webset_id, search_id)
            elif now - stopped_at > CANCEL_GRACE_SECONDS:
                break
            await sleep(poll_seconds())
        progress = progress_of(search)
        cost = cost_of(search)
        span.set_attribute("exa.status", search["status"])
        span.set_attribute("exa.found", progress["found"])
        span.set_attribute("exa.analyzed", progress["analyzed"])
        if cost is not None:
            span.set_attribute("exa.cost_dollars", cost)
        if webset.get("dashboardUrl"):
            span.set_attribute("exa.dashboard_url", webset["dashboardUrl"])
        set_json_output(
            span,
            {
                "status": search["status"],
                "stopped": stopped,
                "polls": polls,
                "found": progress["found"],
                "analyzed": progress["analyzed"],
                "cost_dollars": cost,
            },
        )
    return {"search": search, "webset": webset, "stopped": stopped}


FINISHED_RESULTS = {"completed", "failed", "canceled"}


def items_done(items: list[dict[str, Any]], expected: int, enrichments: int) -> bool:
    # Every imported company is in, each with a finished result for every
    # enrichment. Import-built websets can stay "running" after this (26c
    # live check), so this, not the webset status, says the work is done.
    if len(items) < expected:
        return False
    return all(
        len(item.get("enrichments") or []) >= enrichments
        and all(
            (e.get("status") or "") in FINISHED_RESULTS
            for e in item.get("enrichments") or []
        )
        for item in items
    )


async def wait_for_webset(
    webset_id: str,
    expected: int,
    enrichments: int,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> dict[str, Any]:
    # For a webset with no search (built from an import of `expected`
    # companies, with `enrichments` enrichments): waits until every item has
    # every result, or the webset is idle. Returns {"webset", "items",
    # "timed_out"}; what is enriched by a timeout is kept.
    settings = get_settings()
    started = time.monotonic()
    polls = 0
    with tool_span("exa.webset.wait", webset_id) as span:
        span.set_attribute("exa.webset_id", webset_id)
        while True:
            webset = await get_webset(webset_id, traced=False)
            items = (await fetch_items(webset_id, None))[0]
            polls += 1
            done = webset["status"] == "idle" or items_done(
                items, expected, enrichments
            )
            span.add_event(
                "poll", {"webset_status": webset["status"], "items": len(items)}
            )
            if done:
                timed_out = False
                break
            if time.monotonic() - started > settings.exa_max_wait_seconds:
                timed_out = True
                break
            await sleep(poll_seconds())
        span.set_attribute("exa.status", webset["status"])
        set_json_output(
            span,
            {
                "status": webset["status"],
                "items": len(items),
                "polls": polls,
                "timed_out": timed_out,
            },
        )
    return {"webset": webset, "items": items, "timed_out": timed_out}
