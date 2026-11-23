"""A fake get_llm for tests: structured replies by schema name, no network."""

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from langchain_core.messages import AIMessage
from pydantic import BaseModel

Reply = BaseModel | Callable[[list], BaseModel | None] | None


def fake_llm(replies: dict[str, Reply], calls: list[str], names: list[str]) -> Callable:
    # replies maps an output schema name to a fixed reply or a function of messages.
    # A None reply comes back as empty content, like a reply that fits no schema.
    # calls records schema names; names records the run_name each call was given.
    def get_llm(kind: str) -> Any:
        async def ainvoke(
            messages: list, response_format: type, config: dict
        ) -> AIMessage:
            calls.append(response_format.__name__)
            names.append(config["run_name"])
            reply = replies.get(response_format.__name__)
            parsed = reply(messages) if callable(reply) else reply
            return AIMessage(
                parsed.model_dump_json() if parsed is not None else "",
                usage_metadata={
                    "input_tokens": 100,
                    "output_tokens": 20,
                    "total_tokens": 120,
                },
            )

        return SimpleNamespace(ainvoke=ainvoke)

    return get_llm
