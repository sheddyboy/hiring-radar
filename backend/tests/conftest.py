import os

os.environ.setdefault("ENV", "local")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault(
    "DATABASE_URL_DIRECT", "postgresql+asyncpg://test:test@localhost/test"
)
os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
os.environ.setdefault("PHOENIX_ENABLED", "false")
# Refresh tests never search for roles unless a test turns it on.
os.environ.setdefault("SEARCH_ROLES_ENABLED", "false")

# Never read the developer's backend/.env in tests, so real keys and local
# settings cannot change results. Must run before anything calls get_settings().
from app.config import Settings  # noqa: E402

Settings.model_config["env_file"] = None

import json  # noqa: E402
from collections.abc import AsyncIterator, Callable, Iterator  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import httpx  # noqa: E402
import jwt  # noqa: E402
import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from opentelemetry.sdk.trace import TracerProvider  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (  # noqa: E402
    InMemorySpanExporter,
)

from app import auth, tracing  # noqa: E402
from app.db import get_conn  # noqa: E402
from app.integrations import http  # noqa: E402
from app.main import app  # noqa: E402
from tests.tokens import TEST_KEY  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
Handler = Callable[[httpx.Request], httpx.Response]


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


@pytest.fixture(autouse=True)
def local_jwks(monkeypatch: pytest.MonkeyPatch) -> None:
    # Replace the Supabase JWKS fetch with the local test public key.
    key = jwt.PyJWK.from_dict(
        json.loads(jwt.algorithms.ECAlgorithm.to_jwk(TEST_KEY.public_key()))
        | {"alg": "ES256"}
    )
    monkeypatch.setattr(auth, "get_signing_key", lambda token: key)


@pytest.fixture
def no_db() -> Iterator[None]:
    # Routes that need a connection get a dummy; tests patch the query functions.
    async def fake_conn() -> AsyncIterator[None]:
        yield None

    app.dependency_overrides[get_conn] = fake_conn
    yield
    app.dependency_overrides.pop(get_conn, None)


@pytest.fixture(autouse=True)
def no_real_http(monkeypatch: pytest.MonkeyPatch) -> None:
    # Tests never call external APIs: outbound HTTP fails unless a test
    # installs mock_http, which replaces this client.
    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError(
            f"real HTTP call in a test: {request.method} {request.url}"
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(refuse))
    monkeypatch.setattr(http, "get_http_client", lambda: client)


@pytest.fixture
def mock_http(monkeypatch: pytest.MonkeyPatch) -> Callable[[Handler], list]:
    # Route all outbound HTTP to a handler and record the requests it saw.
    def install(handler: Handler) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def record(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return handler(request)

        # Follows redirects like the real client in app.integrations.http.
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(record), follow_redirects=True
        )
        monkeypatch.setattr(http, "get_http_client", lambda: client)
        monkeypatch.setattr(http, "BACKOFF_SECONDS", 0)
        return seen

    return install


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> InMemorySpanExporter:
    # A local provider, so tests see finished spans without a global SDK setup.
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(tracing.trace, "get_tracer", provider.get_tracer)
    return exporter
