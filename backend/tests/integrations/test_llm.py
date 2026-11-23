from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from pydantic import BaseModel

from app.config import get_settings
from app.integrations import llm
from app.integrations.llm import get_llm


@pytest.fixture(autouse=True)
def clear_cache():
    get_llm.cache_clear()
    yield
    get_llm.cache_clear()


def test_models_come_from_settings(api_keys, monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "openai_model_fast", "test-fast")
    monkeypatch.setattr(settings, "openai_model_smart", "test-smart")
    fast, smart = get_llm("fast"), get_llm("smart")
    assert fast.model_name == "test-fast"
    assert smart.model_name == "test-smart"
    assert fast.temperature == 0
    assert fast.request_timeout == settings.openai_timeout_seconds
    assert fast.max_retries == settings.openai_max_retries


def test_requires_key() -> None:
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        get_llm("fast")


class Answer(BaseModel):
    value: int


def fixed_reply(content: str) -> Any:
    # Stands in for ChatOpenAI: returns one message and records the call.
    seen: dict[str, Any] = {}

    async def ainvoke(messages: list, response_format: type, config: dict) -> Any:
        seen.update(response_format=response_format, run_name=config["run_name"])
        usage = {"input_tokens": 7, "output_tokens": 3, "total_tokens": 10}
        return AIMessage(content, usage_metadata=usage)

    return lambda kind: SimpleNamespace(ainvoke=ainvoke), seen


async def test_call_llm_parses_reply_and_counts_tokens(monkeypatch) -> None:
    get_llm, seen = fixed_reply('{"value": 4}')
    monkeypatch.setattr(llm, "get_llm", get_llm)
    parsed, counts = await llm.call_llm("node", "fast", Answer, [])
    assert parsed == Answer(value=4)
    assert counts == {"llm_calls": 1, "input_tokens": 7, "output_tokens": 3}
    assert seen == {"response_format": Answer, "run_name": "node.llm"}


async def test_call_llm_returns_none_when_reply_does_not_fit(monkeypatch) -> None:
    get_llm, _ = fixed_reply("not json")
    monkeypatch.setattr(llm, "get_llm", get_llm)
    parsed, counts = await llm.call_llm("node", "fast", Answer, [])
    assert parsed is None
    assert counts["llm_calls"] == 1
