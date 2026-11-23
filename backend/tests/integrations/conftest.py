from collections.abc import Iterator

import pytest
from pydantic import SecretStr

from app.config import get_settings


@pytest.fixture
def api_keys(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    settings = get_settings()
    monkeypatch.setattr(settings, "companies_house_api_key", SecretStr("ch-test"))
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("sk-test"))
    monkeypatch.setattr(settings, "exa_api_key", SecretStr("exa-test-key"))
    yield
