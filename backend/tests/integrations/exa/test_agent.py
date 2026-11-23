import json

import httpx
import pytest

from app.config import get_settings
from app.integrations.exa import agent
from tests.conftest import load_fixture

RUN = load_fixture("exa_agent_run.json")
RUN_ID = RUN["id"]


async def no_sleep(seconds: float) -> None:
    return None


async def test_create_run_posts_body_and_traces_query(
    mock_http, api_keys, spans
) -> None:
    seen = mock_http(
        lambda req: httpx.Response(
            200, json={**RUN, "status": "queued", "output": None}
        )
    )
    body = {"query": "Research Acme Pay", "effort": "medium", "outputSchema": {}}
    run = await agent.create_run(body)

    assert run["id"] == RUN_ID
    (request,) = seen
    assert (request.method, request.url.path) == ("POST", "/agent/runs")
    assert request.headers["x-api-key"] == "exa-test-key"
    assert json.loads(request.content) == body
    (span,) = spans.get_finished_spans()
    assert span.name == "exa.agent.create"
    assert span.attributes["exa.effort"] == "medium"
    assert json.loads(span.attributes["input.value"]) == {
        "query": "Research Acme Pay",
        "effort": "medium",
    }


async def test_wait_polls_until_done_and_records_polls(
    mock_http, api_keys, spans
) -> None:
    replies = [
        {**RUN, "status": "queued", "output": None},
        {**RUN, "status": "running", "output": None},
        RUN,
    ]
    seen = mock_http(lambda req: httpx.Response(200, json=replies.pop(0)))
    run, timed_out = await agent.wait_for_run(RUN_ID, sleep=no_sleep)

    assert (run["status"], timed_out) == ("completed", False)
    assert [r.url.path for r in seen] == [f"/agent/runs/{RUN_ID}"] * 3
    # One span for the wait; the polls are its events, not spans each.
    (span,) = spans.get_finished_spans()
    assert span.name == "exa.agent.wait"
    assert [e.attributes["status"] for e in span.events] == [
        "queued",
        "running",
        "completed",
    ]
    assert span.attributes["exa.cost_dollars"] == pytest.approx(0.1)
    # The research text never goes on the wait span.
    assert "Acme Pay builds" not in json.dumps(dict(span.attributes))


async def test_wait_cancels_a_run_that_takes_too_long(
    mock_http, api_keys, monkeypatch
) -> None:
    monkeypatch.setattr(get_settings(), "exa_max_wait_seconds", -1)

    def exa(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/cancel"):
            return httpx.Response(
                200, json={**RUN, "status": "cancelled", "output": None}
            )
        return httpx.Response(200, json={**RUN, "status": "running", "output": None})

    seen = mock_http(exa)
    run, timed_out = await agent.wait_for_run(RUN_ID, sleep=no_sleep)

    assert (run["status"], timed_out) == ("cancelled", True)
    assert seen[-1].method == "POST"
    assert seen[-1].url.path == f"/agent/runs/{RUN_ID}/cancel"
