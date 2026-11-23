"""Shared outbound HTTP client: timeouts, a clear user agent and small retries."""

import asyncio
import logging
from functools import lru_cache
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

MAX_RETRIES = 2
BACKOFF_SECONDS = 1.0
RETRY_STATUSES = {429, 500, 502, 503, 504}


@lru_cache
def get_http_client() -> httpx.AsyncClient:
    settings = get_settings()
    if settings.demo_mode == "replay":
        # Imported here: integrations never import features otherwise.
        from app.features.demo.replay_http import replay_client

        return replay_client()
    return httpx.AsyncClient(
        timeout=settings.http_timeout_seconds,
        headers={"User-Agent": settings.http_user_agent},
        follow_redirects=True,
    )


async def close_http_client() -> None:
    if get_http_client.cache_info().currsize:
        await get_http_client().aclose()
        get_http_client.cache_clear()


async def request(method: str, url: str, **kwargs: Any) -> httpx.Response:
    # Retries on rate limits, server errors and network errors, then gives up.
    # Raises httpx.HTTPStatusError for error statuses after the last attempt.
    client = get_http_client()
    for attempt in range(MAX_RETRIES + 1):
        last = attempt == MAX_RETRIES
        try:
            response = await client.request(method, url, **kwargs)
        except httpx.TransportError as exc:
            if last:
                raise
            logger.warning("HTTP %s %s failed (%s), retrying", method, url, exc)
        else:
            if response.status_code not in RETRY_STATUSES or last:
                response.raise_for_status()
                return response
            logger.warning(
                "HTTP %s %s returned %s, retrying", method, url, response.status_code
            )
        await asyncio.sleep(BACKOFF_SECONDS * 2**attempt)
    raise AssertionError("unreachable")
