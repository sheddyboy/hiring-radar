import json
import logging

import httpx
import pytest

from app.integrations.exa.client import cost_of, cost_parts, exa_request, summary
from tests.conftest import load_fixture


async def test_exa_request_sends_key_and_body(mock_http, api_keys) -> None:
    seen = mock_http(lambda req: httpx.Response(200, json={"id": "webset_1"}))
    data = await exa_request(
        "POST", "/websets/v0/websets", "exa.test", body={"title": "t"}
    )

    assert data == {"id": "webset_1"}
    request = seen[0]
    assert str(request.url) == "https://api.exa.ai/websets/v0/websets"
    assert request.headers["x-api-key"] == "exa-test-key"
    assert json.loads(request.content) == {"title": "t"}


async def test_exa_request_requires_key(mock_http) -> None:
    mock_http(lambda req: httpx.Response(200, json={}))
    with pytest.raises(RuntimeError, match="EXA_API_KEY"):
        await exa_request("GET", "/search", "exa.test")


async def test_exa_error_body_is_logged_without_the_key(
    mock_http, api_keys, caplog, spans
) -> None:
    mock_http(lambda req: httpx.Response(400, json=load_fixture("exa_error_400.json")))
    with caplog.at_level(logging.ERROR), pytest.raises(httpx.HTTPStatusError):
        await exa_request("POST", "/websets/v0/websets", "exa.test", body={})

    assert "at most 5 items" in caplog.text
    assert "exa-test-key" not in caplog.text
    (span,) = spans.get_finished_spans()
    assert span.attributes["exa.http_status"] == 400


async def test_exa_request_span_has_ids_status_and_cost(
    mock_http, api_keys, spans
) -> None:
    webset = load_fixture("exa_webset_idle.json")
    search = webset["searches"][0]
    mock_http(lambda req: httpx.Response(200, json=search))
    await exa_request("GET", "/x", "exa.test", attributes={"exa.webset_id": "ws"})

    (span,) = spans.get_finished_spans()
    assert span.name == "exa.test"
    assert span.attributes["exa.id"] == search["id"]
    assert span.attributes["exa.status"] == "completed"
    assert span.attributes["exa.cost_dollars"] == pytest.approx(1.126)
    assert span.attributes["exa.webset_id"] == "ws"
    output = json.loads(span.attributes["output.value"])
    assert output["progress"]["found"] == 27
    assert "criteria" not in output


async def test_untraced_request_opens_no_span(mock_http, api_keys, spans) -> None:
    mock_http(lambda req: httpx.Response(200, json={}))
    await exa_request("GET", "/x", None)
    assert spans.get_finished_spans() == ()


def test_cost_of() -> None:
    assert cost_of({"costDollars": {"total": 0.25}}) == 0.25
    assert cost_of({"costDollars": {"total": 1}}) == 1.0
    assert cost_of({"costDollars": None}) is None
    assert cost_of({}) is None


def test_summary_keeps_short_fields_only() -> None:
    body = {
        "id": "w",
        "status": "idle",
        "dashboardUrl": "https://websets.exa.ai/w",
        "searches": [{"query": "long"}],
        "costDollars": {"total": 0.5},
    }
    assert summary(body) == {
        "id": "w",
        "status": "idle",
        "dashboardUrl": "https://websets.exa.ai/w",
        "cost_dollars": 0.5,
    }


def test_cost_parts_keeps_exas_split_by_our_names() -> None:
    body = {"costDollars": {"total": 1.126, "agentCompute": 0.626, "search": 0.5}}
    assert cost_parts(body) == {"cost_agent_compute": 0.626, "cost_search": 0.5}
    assert cost_parts({"costDollars": {"total": 0.2}}) == {}
    assert cost_parts({"costDollars": None}) == {}
    assert cost_parts({}) == {}
