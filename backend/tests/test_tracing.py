from types import SimpleNamespace
from uuid import uuid4

import pytest
from openinference.instrumentation import get_attributes_from_context
from opentelemetry import trace

from app import tracing
from app.config import get_settings
from app.tracing import (
    chain_span,
    run_trace_context,
    set_json_output,
    set_output,
    set_result_count,
    set_tool_result,
    setup_tracing,
    shutdown_tracing,
    tool_span,
)


def test_setup_tracing_disabled_does_not_register(monkeypatch) -> None:
    import phoenix.otel

    def fail(**kwargs):
        raise AssertionError("register should not be called")

    monkeypatch.setattr(phoenix.otel, "register", fail)
    setup_tracing(get_settings())


def test_setup_tracing_failure_is_not_fatal(monkeypatch, caplog) -> None:
    import phoenix.otel

    def boom(**kwargs):
        raise ConnectionError("phoenix down")

    monkeypatch.setattr(phoenix.otel, "register", boom)
    settings = get_settings().model_copy(update={"phoenix_enabled": True})
    setup_tracing(settings)
    assert "Tracing setup failed" in caplog.text


def test_setup_tracing_uses_traces_endpoint(monkeypatch) -> None:
    import phoenix.otel

    seen = {}
    monkeypatch.setattr(phoenix.otel, "register", lambda **kw: seen.update(kw))
    settings = get_settings().model_copy(update={"phoenix_enabled": True})
    setup_tracing(settings)
    assert seen["endpoint"] == "http://localhost:6006/v1/traces"
    assert seen["project_name"] == "hiring-radar-dev"
    assert seen["auto_instrument"] is True


def make_run() -> dict:
    return {"id": uuid4(), "org_id": uuid4(), "project_id": uuid4(), "kind": "demo"}


def test_run_trace_context_sets_session_and_metadata() -> None:
    run = make_run()
    with run_trace_context(run):
        attrs = dict(get_attributes_from_context())
    assert attrs["session.id"] == str(run["id"])
    assert str(run["project_id"]) in attrs["metadata"]
    assert str(run["org_id"]) in attrs["metadata"]
    assert dict(get_attributes_from_context()) == {}


def test_tool_span_works_without_tracing() -> None:
    with tool_span("test.span", "query") as span:
        span.set_attribute("result_count", 1)


def test_shutdown_tracing_flushes_the_provider(monkeypatch) -> None:
    calls = []
    provider = SimpleNamespace(shutdown=lambda: calls.append("shutdown"))
    monkeypatch.setattr(tracing.trace, "get_tracer_provider", lambda: provider)
    shutdown_tracing()
    assert calls == ["shutdown"]


def test_shutdown_tracing_failure_is_not_fatal(monkeypatch, caplog) -> None:
    def boom():
        raise ConnectionError("phoenix down")

    provider = SimpleNamespace(shutdown=boom)
    monkeypatch.setattr(tracing.trace, "get_tracer_provider", lambda: provider)
    shutdown_tracing()
    assert "Tracing shutdown failed" in caplog.text


def test_shutdown_tracing_without_sdk_provider_is_a_no_op(monkeypatch) -> None:
    monkeypatch.setattr(
        tracing.trace, "get_tracer_provider", lambda: trace.NoOpTracerProvider()
    )
    shutdown_tracing()


def test_api_request_tracing_is_off() -> None:
    from app.main import create_app

    assert create_app()._telemetry["tracing"] is False


def test_run_trace_context_opens_a_root_run_span(spans) -> None:
    run = make_run()
    with run_trace_context(run) as span:
        set_output(span, '{"llm_calls": 1}')
    (root,) = spans.get_finished_spans()
    assert root.name == "run.demo"
    assert root.parent is None
    assert root.attributes["openinference.span.kind"] == "CHAIN"
    assert root.attributes["session.id"] == str(run["id"])
    assert root.attributes["output.value"] == '{"llm_calls": 1}'


def test_failed_run_marks_the_run_span_as_error(spans) -> None:
    with pytest.raises(ValueError), run_trace_context(make_run()):
        raise ValueError("boom")
    (root,) = spans.get_finished_spans()
    assert root.status.status_code == trace.StatusCode.ERROR


def test_tool_span_nests_under_the_run_span(spans) -> None:
    with run_trace_context(make_run()), tool_span("test.tool", "query") as span:
        set_result_count(span, 3)
    tool, root = spans.get_finished_spans()
    assert tool.parent.span_id == root.context.span_id
    assert tool.context.trace_id == root.context.trace_id
    assert tool.attributes["result_count"] == 3
    assert tool.attributes["output.value"] == "3 results"
    assert tool.attributes["session.id"] == root.attributes["session.id"]


def test_tool_span_prefers_the_current_langchain_span(spans, monkeypatch) -> None:
    # Inside a graph node the node span is not the active OTel span, so
    # tool_span asks OpenInference for it.
    with trace.get_tracer("test").start_as_current_span("node") as node:
        pass
    monkeypatch.setattr(tracing, "get_current_span", lambda: node)
    with run_trace_context(make_run()), tool_span("test.tool", "query"):
        pass
    tool = next(s for s in spans.get_finished_spans() if s.name == "test.tool")
    assert tool.parent.span_id == node.get_span_context().span_id


def test_chain_span_groups_tool_spans_under_the_run(spans) -> None:
    with run_trace_context(make_run()), chain_span("unit", "Acme (acme.com)") as unit:
        with tool_span("test.tool", "query"):
            pass
        set_json_output(unit, {"filled": {"size_band": "https://x"}})
    tool, chain, root = spans.get_finished_spans()
    assert chain.attributes["openinference.span.kind"] == "CHAIN"
    assert chain.parent.span_id == root.context.span_id
    assert tool.parent.span_id == chain.context.span_id
    assert chain.attributes["output.mime_type"] == "application/json"
    assert '"size_band"' in chain.attributes["output.value"]


def test_set_tool_result_gives_count_and_details_as_json(spans) -> None:
    with tool_span("test.span", "query") as span:
        set_tool_result(span, 0, {"reason": "missing"})
    (done,) = spans.get_finished_spans()
    assert done.attributes["result_count"] == 0
    assert done.attributes["output.value"] == '{"count": 0, "reason": "missing"}'
    assert done.attributes["output.mime_type"] == "application/json"


def test_spans_open_outside_langgraph() -> None:
    # A fresh interpreter, since this test process already loaded LangGraph:
    # Exa code paths open spans with no graph and must not raise.
    import subprocess
    import sys

    code = (
        "from app.tracing import chain_span, tool_span\n"
        "with chain_span('outer', 'x'):\n"
        "    with tool_span('inner', 'y'):\n"
        "        pass\n"
        "print('ok')\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "ok"


def test_tool_span_nests_under_chain_span(spans) -> None:
    with chain_span("outer", "x"):
        with tool_span("inner", "y"):
            pass
    inner, outer = spans.get_finished_spans()
    assert inner.parent.span_id == outer.context.span_id


def test_trace_url_masks_people_pages() -> None:
    assert tracing.trace_url("https://www.linkedin.com/in/someone") == (
        "linkedin.com (not a company page)"
    )
    assert tracing.trace_url("https://linkedin.com/company/acme") == (
        "https://linkedin.com/company/acme"
    )
    assert tracing.trace_url("https://acme.com/about") == "https://acme.com/about"
