import json

import httpx
import pytest

from app.config import get_settings
from app.integrations.exa import websets
from tests.conftest import load_fixture

WEBSET_ID = load_fixture("exa_webset_idle.json")["id"]
SEARCH_ID = load_fixture("exa_webset_idle.json")["searches"][0]["id"]


async def no_sleep(seconds: float) -> None:
    return None


async def test_create_webset_posts_body_and_traces_search(
    mock_http, api_keys, spans
) -> None:
    seen = mock_http(
        lambda req: httpx.Response(201, json=load_fixture("exa_webset_created.json"))
    )
    body = {
        "externalId": "project-1",
        "search": {
            "query": "UK healthtech scale-ups",
            "count": 30,
            "criteria": [{"description": "HQ in the UK"}],
        },
    }
    webset = await websets.create_webset(body)

    assert webset["id"] == WEBSET_ID
    assert json.loads(seen[0].content) == body
    (span,) = spans.get_finished_spans()
    assert span.name == "exa.webset.create"
    assert span.attributes["exa.external_id"] == "project-1"
    assert json.loads(span.attributes["input.value"]) == {
        "query": "UK healthtech scale-ups",
        "count": 30,
        "criteria": ["HQ in the UK"],
    }
    assert span.attributes["exa.dashboard_url"].endswith(WEBSET_ID)


async def test_create_search_posts_to_the_webset(mock_http, api_keys) -> None:
    seen = mock_http(
        lambda req: httpx.Response(200, json=load_fixture("exa_search_created.json"))
    )
    search = await websets.create_search(
        WEBSET_ID, {"query": "q", "count": 5, "behavior": "append"}
    )

    assert search["behavior"] == "append"
    assert seen[0].url.path == f"/websets/v0/websets/{WEBSET_ID}/searches"


async def test_list_items_pages_and_strips_large_fields(
    mock_http, api_keys, spans
) -> None:
    pages = {
        None: load_fixture("exa_items_page1.json"),
        "cursor_page_2": load_fixture("exa_items_page2.json"),
    }
    # The fixture items are already slimmed; put the fields back to see them go.
    pages[None]["data"][0]["properties"]["content"] = "page text"
    pages[None]["data"][0]["properties"]["company"]["logoUrl"] = (
        "https://media.licdn.com/logo.png"
    )
    seen = mock_http(
        lambda req: httpx.Response(200, json=pages[req.url.params.get("cursor")])
    )
    items = await websets.list_items(WEBSET_ID, SEARCH_ID)

    assert len(items) == 12
    assert "content" not in items[0]["properties"]
    assert "logoUrl" not in items[0]["properties"]["company"]
    assert [r.url.params["sourceId"] for r in seen] == [SEARCH_ID, SEARCH_ID]
    assert seen[0].url.params["limit"] == "100"
    (span,) = spans.get_finished_spans()
    assert span.name == "exa.items.list"
    assert json.loads(span.attributes["output.value"]) == {"pages": 2, "items": 12}


async def test_wait_for_search_polls_until_idle(mock_http, api_keys, spans) -> None:
    replies = [
        load_fixture("exa_webset_running.json"),
        load_fixture("exa_webset_running.json"),
        load_fixture("exa_webset_idle.json"),
    ]
    mock_http(lambda req: httpx.Response(200, json=replies.pop(0)))
    progress: list[str] = []

    async def on_progress(search: dict) -> None:
        progress.append(search["status"])

    done = await websets.wait_for_search(WEBSET_ID, SEARCH_ID, on_progress, no_sleep)

    assert done["stopped"] is None
    assert done["search"]["status"] == "completed"
    assert progress == ["running", "running", "completed"]
    (span,) = spans.get_finished_spans()
    assert span.name == "exa.search.wait"
    assert [e.name for e in span.events] == ["poll", "poll", "poll"]
    assert span.events[0].attributes["found"] == 5
    assert span.attributes["exa.found"] == 27
    assert span.attributes["exa.cost_dollars"] == pytest.approx(1.126)
    assert json.loads(span.attributes["output.value"])["polls"] == 3


async def test_wait_for_search_waits_for_enrichments(mock_http, api_keys) -> None:
    # The search can finish while enrichments still run (webset not idle).
    enriching = load_fixture("exa_webset_idle.json")
    enriching["status"] = "running"
    replies = [enriching, load_fixture("exa_webset_idle.json")]
    seen = mock_http(lambda req: httpx.Response(200, json=replies.pop(0)))

    done = await websets.wait_for_search(WEBSET_ID, SEARCH_ID, sleep=no_sleep)

    assert done["webset"]["status"] == "idle"
    assert len(seen) == 2


async def test_wait_for_search_cancels_on_timeout(
    mock_http, api_keys, monkeypatch
) -> None:
    monkeypatch.setattr(get_settings(), "exa_max_wait_seconds", -1)
    monkeypatch.setattr(websets, "CANCEL_GRACE_SECONDS", -1)
    seen = mock_http(
        lambda req: httpx.Response(200, json=load_fixture("exa_webset_running.json"))
    )
    done = await websets.wait_for_search(WEBSET_ID, SEARCH_ID, sleep=no_sleep)

    assert done["stopped"] == "timeout"
    cancels = [r for r in seen if r.url.path.endswith(f"/searches/{SEARCH_ID}/cancel")]
    assert len(cancels) == 1


async def test_stop_check_cancels_then_waits_for_enrichments(
    mock_http, api_keys, spans
) -> None:
    replies = [
        load_fixture("exa_webset_running.json"),
        load_fixture("exa_webset_idle.json"),
    ]

    def reply(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            return httpx.Response(200, json={"id": SEARCH_ID, "status": "canceled"})
        return httpx.Response(200, json=replies.pop(0))

    seen = mock_http(reply)
    checked: list[int] = []

    def stop_when(search: dict) -> str | None:
        checked.append(search["progress"]["found"])
        return "run_budget"

    done = await websets.wait_for_search(
        WEBSET_ID, SEARCH_ID, sleep=no_sleep, stop_when=stop_when
    )

    assert done["stopped"] == "run_budget"
    assert checked == [5]
    assert [r.method for r in seen] == ["GET", "POST", "GET"]
    (span,) = [s for s in spans.get_finished_spans() if s.name == "exa.search.wait"]
    assert [e.name for e in span.events] == ["poll", "stop", "poll"]
    assert json.loads(span.attributes["output.value"])["stopped"] == "run_budget"


async def test_queue_time_is_limited_separately(
    mock_http, api_keys, monkeypatch
) -> None:
    # A search still queued at Exa is not "running", so only the queue limit
    # applies to it.
    queued = load_fixture("exa_webset_created.json")
    monkeypatch.setattr(get_settings(), "exa_max_wait_seconds", -1)
    replies = [queued, load_fixture("exa_webset_idle.json")]

    def reply(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            return httpx.Response(200, json={"id": SEARCH_ID, "status": "canceled"})
        return httpx.Response(200, json=replies.pop(0))

    mock_http(reply)
    done = await websets.wait_for_search(WEBSET_ID, SEARCH_ID, sleep=no_sleep)
    assert done["stopped"] is None

    monkeypatch.setattr(get_settings(), "exa_queue_wait_seconds", -1)
    monkeypatch.setattr(websets, "CANCEL_GRACE_SECONDS", -1)
    replies[:] = [queued, queued]
    done = await websets.wait_for_search(WEBSET_ID, SEARCH_ID, sleep=no_sleep)
    assert done["stopped"] == "timeout"


async def test_wait_for_search_fails_on_unknown_search(mock_http, api_keys) -> None:
    mock_http(
        lambda req: httpx.Response(200, json=load_fixture("exa_webset_idle.json"))
    )
    with pytest.raises(RuntimeError, match="not in webset"):
        await websets.wait_for_search(WEBSET_ID, "wsearch_missing", sleep=no_sleep)


def enriched_item(*statuses: str) -> dict:
    return {
        "id": "witem_1",
        "properties": {"url": "https://a.com"},
        "enrichments": [
            {"status": s, "enrichmentId": f"e{i}"} for i, s in enumerate(statuses)
        ],
    }


async def test_import_webset_wait_ends_when_items_are_done(mock_http, api_keys) -> None:
    # Seen live: an import-built webset stayed "running" with every item done.
    running = {**load_fixture("exa_webset_idle.json"), "status": "running"}
    pages = [
        {"data": [enriched_item("completed", "pending")], "hasMore": False},
        {"data": [enriched_item("completed", "failed")], "hasMore": False},
    ]

    def reply(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/items"):
            return httpx.Response(200, json=pages.pop(0))
        return httpx.Response(200, json=running)

    mock_http(reply)
    done = await websets.wait_for_webset(WEBSET_ID, 1, 2, sleep=no_sleep)
    assert done["timed_out"] is False
    assert len(done["items"]) == 1
    assert pages == []


def test_items_done() -> None:
    assert websets.items_done([enriched_item("completed", "completed")], 1, 2)
    assert not websets.items_done([enriched_item("completed")], 1, 2)
    assert not websets.items_done([enriched_item("completed", "completed")], 2, 2)
    assert not websets.items_done([enriched_item("completed", "pending")], 1, 2)


async def test_preview_posts_the_search_and_asks_for_items(
    mock_http, api_keys, spans
) -> None:
    seen = mock_http(
        lambda req: httpx.Response(200, json=load_fixture("exa_preview.json"))
    )
    search = {
        "query": "UK fintech scale-ups",
        "entity": {"type": "company"},
        "count": 10,
    }
    body = await websets.preview(search)

    [request] = seen
    assert request.method == "POST"
    assert request.url.path == "/websets/v0/websets/preview"
    assert request.url.params["search"] == "true"
    assert request.headers["x-api-key"] == "exa-test-key"
    assert json.loads(request.content) == {"search": search}
    assert len(body["items"]) == 2
    [span] = spans.get_finished_spans()
    assert span.name == "exa.webset.preview"
    # The span output is the short summary: never the items' page text.
    assert "Full page text" not in str(span.attributes)


async def test_preview_422_raises(mock_http, api_keys) -> None:
    mock_http(
        lambda req: httpx.Response(422, json=load_fixture("exa_preview_422.json"))
    )
    with pytest.raises(httpx.HTTPStatusError):
        await websets.preview({"query": "?", "count": 10})
