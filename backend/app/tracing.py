"""Arize Phoenix tracing: setup, per-run root span and manual tool spans.

Each run is one trace: run_trace_context() opens a "run.<kind>" root span.
LLM calls and LangGraph steps are traced by the LangChain auto-instrumentation.
Integration calls (search, registries, fetches) use tool_span() and nest under
the graph node or run that made them. chain_span() groups one unit of work
inside a run, such as one company in an enrich run.
"""

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlparse

# get_current_span() reads the current LangChain run through this submodule,
# which only LangGraph loads; without it, spans outside a graph would raise.
import langchain_core.runnables  # noqa: F401
from openinference.instrumentation import get_attributes_from_context, using_attributes
from openinference.instrumentation.langchain import get_current_span
from openinference.semconv.trace import OpenInferenceSpanKindValues, SpanAttributes
from opentelemetry import trace

from app.config import Settings

logger = logging.getLogger(__name__)

TRACES_PATH = "/v1/traces"


def setup_tracing(settings: Settings) -> None:
    # Tracing must never stop the app: if Phoenix is unreachable, spans are dropped.
    if not settings.phoenix_enabled:
        logger.info("Tracing disabled")
        return
    try:
        from phoenix.otel import register

        endpoint = settings.phoenix_collector_endpoint.rstrip("/")
        if not endpoint.endswith(TRACES_PATH):
            endpoint += TRACES_PATH
        api_key = settings.phoenix_api_key
        register(
            project_name=settings.phoenix_project_name,
            endpoint=endpoint,
            api_key=api_key.get_secret_value() if api_key else None,
            batch=True,
            auto_instrument=True,
            verbose=False,
        )
        logger.info("Tracing to Phoenix project %s", settings.phoenix_project_name)
    except Exception:
        logger.warning("Tracing setup failed, continuing without it", exc_info=True)


def shutdown_tracing() -> None:
    # Sends spans still waiting in the batch, so a stopping process keeps its
    # last few seconds of traces. A no-op when tracing is off; never raises.
    shutdown = getattr(trace.get_tracer_provider(), "shutdown", None)
    if shutdown is None:
        return
    try:
        shutdown()
    except Exception:
        logger.warning("Tracing shutdown failed", exc_info=True)


def trace_url(url: str) -> str:
    # LinkedIn URLs other than company pages (e.g. /in/ profiles) name people,
    # so traces only say what kind of page it was.
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if (host == "linkedin.com" or host.endswith(".linkedin.com")) and not (
        parsed.path.startswith("/company/")
    ):
        return "linkedin.com (not a company page)"
    return url


def current_parent() -> trace.Span | None:
    # The current LangChain run (a graph node) when there is one, since its
    # spans are not the active OTel span. Never lets tracing break a caller.
    try:
        return get_current_span()
    except Exception:
        logger.debug("No LangChain parent span", exc_info=True)
        return None


@contextmanager
def open_span(
    name: str, kind: OpenInferenceSpanKindValues, input_value: str
) -> Iterator[trace.Span]:
    # Parent is the current LangChain run when there is one, otherwise the
    # active OTel span.
    parent = current_parent()
    context = trace.set_span_in_context(parent) if parent is not None else None
    tracer = trace.get_tracer(__name__)
    with tracer.start_as_current_span(name, context=context) as span:
        span.set_attribute(SpanAttributes.OPENINFERENCE_SPAN_KIND, kind.value)
        span.set_attribute(SpanAttributes.INPUT_VALUE, input_value)
        # Carry the run's session_id and metadata onto manual spans too.
        for key, value in get_attributes_from_context():
            span.set_attribute(key, value)
        yield span


@contextmanager
def run_trace_context(run: dict[str, Any]) -> Iterator[trace.Span]:
    # One root span per run, so all its steps share one trace. session_id = run_id,
    # so traces group by run and match its logs. An exception marks it ERROR.
    metadata = {
        "run_id": str(run["id"]),
        "org_id": str(run["org_id"]),
        "project_id": str(run["project_id"]),
        "kind": run["kind"],
    }
    with using_attributes(session_id=str(run["id"]), metadata=metadata):
        with open_span(
            f"run.{run['kind']}", OpenInferenceSpanKindValues.CHAIN, run["kind"]
        ) as span:
            yield span


@contextmanager
def tool_span(name: str, input_value: str) -> Iterator[trace.Span]:
    # Manual span for an integration call. Callers may record result counts,
    # URLs and short labels; never full page contents or secrets.
    with open_span(name, OpenInferenceSpanKindValues.TOOL, input_value) as span:
        yield span


@contextmanager
def chain_span(name: str, input_value: str) -> Iterator[trace.Span]:
    # Manual span for one unit of work inside a run (e.g. one company), so its
    # tool and LLM spans nest under it instead of sitting flat under the run.
    with open_span(name, OpenInferenceSpanKindValues.CHAIN, input_value) as span:
        yield span


def set_output(span: trace.Span, value: str) -> None:
    span.set_attribute(SpanAttributes.OUTPUT_VALUE, value)


def set_json_output(span: trace.Span, value: Any) -> None:
    # Phoenix renders the output as JSON when the mime type says so.
    set_output(span, json.dumps(value, default=str))
    span.set_attribute(SpanAttributes.OUTPUT_MIME_TYPE, "application/json")


def set_result_count(span: trace.Span, count: int) -> None:
    # Shown as the span output in Phoenix, so a tool span reads at a glance.
    span.set_attribute("result_count", count)
    set_output(span, f"{count} results")


def set_tool_result(span: trace.Span, count: int, details: dict[str, Any]) -> None:
    # A count plus what decided it, so a trace says why a step found nothing.
    # Short values only (URLs, slugs, domains, flags), never page text.
    span.set_attribute("result_count", count)
    set_json_output(span, {"count": count, **details})
