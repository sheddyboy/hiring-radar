"""One Exa HTTP call: API key, timeout, error logging and its tool span."""

import json
import logging
from contextlib import nullcontext
from typing import Any

import httpx
from opentelemetry import trace

from app.config import get_settings
from app.integrations.http import request
from app.tracing import set_json_output, tool_span

logger = logging.getLogger(__name__)

WEBSETS = "/websets/v0"
# Short fields only for span outputs: ids, status, progress, links, cost.
SUMMARY_KEYS = ("id", "object", "status", "externalId", "dashboardUrl")
ERROR_BODY_CHARS = 500


def api_key() -> str:
    if get_settings().demo_mode == "replay":
        return "demo"
    key = get_settings().exa_api_key
    if key is None:
        raise RuntimeError("EXA_API_KEY is not set")
    return key.get_secret_value()


def cost_of(body: dict[str, Any]) -> float | None:
    # Exa's own estimate, not an invoice; None when it reports no cost.
    cost = body.get("costDollars")
    total = cost.get("total") if isinstance(cost, dict) else None
    return float(total) if isinstance(total, int | float) else None


# Exa's split of a cost, kept on exa_calls.units so the estimates can be
# refitted: agent compute (criteria checks, enrichments) and search.
COST_PARTS = {"agentCompute": "cost_agent_compute", "search": "cost_search"}


def cost_parts(body: dict[str, Any]) -> dict[str, float]:
    # The parts Exa reported, by our unit names; empty when it gave none.
    cost = body.get("costDollars")
    if not isinstance(cost, dict):
        return {}
    return {
        ours: float(cost[theirs])
        for theirs, ours in COST_PARTS.items()
        if isinstance(cost.get(theirs), int | float)
    }


def summary(body: dict[str, Any]) -> dict[str, Any]:
    out = {k: body[k] for k in SUMMARY_KEYS if body.get(k) is not None}
    if isinstance(body.get("progress"), dict):
        out["progress"] = body["progress"]
    cost = cost_of(body)
    if cost is not None:
        out["cost_dollars"] = cost
    return out


def set_exa_attributes(span: trace.Span, body: dict[str, Any]) -> None:
    if body.get("id"):
        span.set_attribute("exa.id", str(body["id"]))
    if body.get("status"):
        span.set_attribute("exa.status", str(body["status"]))
    if body.get("dashboardUrl"):
        span.set_attribute("exa.dashboard_url", str(body["dashboardUrl"]))
    cost = cost_of(body)
    if cost is not None:
        span.set_attribute("exa.cost_dollars", cost)


async def exa_request(
    method: str,
    path: str,
    span_name: str | None,
    *,
    body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    input_value: str | None = None,
    attributes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # span_name None skips the span, for polls that record themselves as
    # events on a caller's span instead of one span each.
    settings = get_settings()
    headers = {"x-api-key": api_key()}
    traced = span_name is not None
    label = input_value or (json.dumps(body) if body else f"{method} {path}")
    with tool_span(span_name, label) if traced else nullcontext() as span:
        if span is not None:
            for key, value in (attributes or {}).items():
                span.set_attribute(key, value)
        try:
            response = await request(
                method,
                f"{settings.exa_base_url}{path}",
                headers=headers,
                json=body,
                params=params,
                timeout=settings.exa_timeout_seconds,
            )
        except httpx.HTTPStatusError as err:
            # Exa's error body says what was wrong with the request.
            if span is not None:
                span.set_attribute("exa.http_status", err.response.status_code)
            logger.error(
                "Exa %s %s failed with %s: %s",
                method,
                path,
                err.response.status_code,
                err.response.text[:ERROR_BODY_CHARS],
            )
            raise
        data = response.json()
        if span is not None:
            set_exa_attributes(span, data)
            set_json_output(span, summary(data))
    return data
