"""Exa Imports: upload our own company list as CSV.

Discovery passes an import as `exclude` so Exa skips companies we already
hold; enrichment builds a webset from one. Creating an import returns an
upload URL; the CSV goes there, then Exa processes it.
"""

import asyncio
import csv
import io
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app.config import get_settings
from app.integrations.exa.client import WEBSETS, exa_request
from app.integrations.http import request
from app.tracing import set_json_output, tool_span

COLUMNS = ("name", "url")
# The url column identifies each company (0-based column index).
IDENTIFIER_COLUMN = 1
FINISHED = {"completed", "failed", "canceled"}


def companies_csv(rows: list[dict[str, str]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow([row.get("name") or "", row["url"]])
    return out.getvalue()


async def create_csv_import(
    rows: list[dict[str, str]],
    title: str,
    metadata: dict[str, str] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> dict[str, Any]:
    # rows are {name, url}. Returns the finished import; raises if Exa
    # rejects the file or it is still processing at exa_max_wait_seconds.
    settings = get_settings()
    data = companies_csv(rows).encode()
    body = {
        "format": "csv",
        "entity": {"type": "company"},
        "title": title,
        "count": len(rows),
        "size": len(data),
        "csv": {"identifier": IDENTIFIER_COLUMN},
        "metadata": metadata or {},
    }
    with tool_span("exa.import.create", f"{title} ({len(rows)} rows)") as span:
        span.set_attribute("exa.rows", len(rows))
        created = await exa_request("POST", f"{WEBSETS}/imports", None, body=body)
        span.set_attribute("exa.import_id", created["id"])
        # The upload URL is pre-signed: no API key goes with the file.
        await request(
            "PUT",
            created["uploadUrl"],
            content=data,
            headers={"Content-Type": "text/csv"},
            timeout=settings.exa_timeout_seconds,
        )
        started = time.monotonic()
        current = created
        while current["status"] not in FINISHED:
            if time.monotonic() - started > settings.exa_max_wait_seconds:
                raise RuntimeError(f"Exa import {created['id']} still processing")
            await sleep(settings.exa_poll_seconds)
            current = await exa_request(
                "GET", f"{WEBSETS}/imports/{created['id']}", None
            )
        span.set_attribute("exa.status", current["status"])
        set_json_output(
            span,
            {
                "id": current["id"],
                "status": current["status"],
                "count": current.get("count"),
                "failed_reason": current.get("failedReason"),
            },
        )
    if current["status"] != "completed":
        raise RuntimeError(
            f"Exa import {current['id']} {current['status']}: "
            f"{current.get('failedReason') or current.get('failedMessage')}"
        )
    return current
