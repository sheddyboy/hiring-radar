import json

import httpx
import pytest

from app.integrations.exa.imports import companies_csv, create_csv_import
from tests.conftest import load_fixture

ROWS = [
    {"name": "Acme, Ltd", "url": "https://acme.com"},
    {"name": "", "url": "https://beta.io"},
]


async def no_sleep(seconds: float) -> None:
    return None


def test_companies_csv_quotes_names() -> None:
    assert companies_csv(ROWS) == (
        'name,url\r\n"Acme, Ltd",https://acme.com\r\n,https://beta.io\r\n'
    )


async def test_import_uploads_csv_then_waits(mock_http, api_keys, spans) -> None:
    created = load_fixture("exa_import_created.json")
    replies = [
        httpx.Response(201, json=created),
        httpx.Response(200),
        httpx.Response(200, json={**created, "status": "processing"}),
        httpx.Response(200, json=load_fixture("exa_import_completed.json")),
    ]
    seen = mock_http(lambda req: replies.pop(0))

    done = await create_csv_import(ROWS, "Exclusions", {"project_id": "p1"}, no_sleep)

    assert done["status"] == "completed"
    create, upload, *polls = seen
    body = json.loads(create.content)
    assert body["format"] == "csv"
    assert body["count"] == 2
    assert body["csv"] == {"identifier": 1}
    assert body["size"] == len(companies_csv(ROWS).encode())
    assert body["metadata"] == {"project_id": "p1"}
    assert upload.method == "PUT"
    assert str(upload.url) == created["uploadUrl"]
    assert "x-api-key" not in upload.headers
    assert upload.content == companies_csv(ROWS).encode()
    assert [p.url.path for p in polls] == ["/websets/v0/imports/import_test_01"] * 2
    (span,) = spans.get_finished_spans()
    assert span.name == "exa.import.create"
    assert span.attributes["exa.import_id"] == "import_test_01"
    assert span.attributes["exa.rows"] == 2


async def test_failed_import_raises(mock_http, api_keys) -> None:
    created = load_fixture("exa_import_created.json")
    failed = {**created, "status": "failed", "failedReason": "invalid_format"}
    replies = [
        httpx.Response(201, json=created),
        httpx.Response(200),
        httpx.Response(200, json=failed),
    ]
    mock_http(lambda req: replies.pop(0))

    with pytest.raises(RuntimeError, match="invalid_format"):
        await create_csv_import(ROWS, "Exclusions", sleep=no_sleep)
