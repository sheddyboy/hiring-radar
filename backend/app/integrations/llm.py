"""The only place ChatOpenAI is created. Model names come from settings."""

import logging
from functools import lru_cache
from typing import Literal

from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, ValidationError

from app.config import get_settings

logger = logging.getLogger(__name__)

LlmKind = Literal["fast", "smart"]


@lru_cache
def get_llm(kind: LlmKind) -> ChatOpenAI:
    # fast: query planning, extraction, checks. smart: fit and relevance scoring.
    settings = get_settings()
    if settings.openai_api_key is None:
        raise RuntimeError("OPENAI_API_KEY is not set")
    models = {"fast": settings.openai_model_fast, "smart": settings.openai_model_smart}
    return ChatOpenAI(
        model=models[kind],
        api_key=settings.openai_api_key,
        # gpt-5 family reasoning models only accept the default temperature, so
        # langchain-openai drops this for them; it applies to other models.
        temperature=0,
        timeout=settings.openai_timeout_seconds,
        max_retries=settings.openai_max_retries,
    )


async def call_llm[T: BaseModel](
    node: str, kind: LlmKind, schema: type[T], messages: list[BaseMessage]
) -> tuple[T | None, dict[str, int]]:
    # Structured call that also reports token usage for runs.stats.
    # Returns None when the reply does not fit the schema, so one bad reply
    # skips a step instead of failing the run.
    if get_settings().demo_mode == "replay":
        from app.features.demo.limits import live_llm
        from app.features.demo.replay_llm import reply

        if not live_llm(node):
            return reply(node, schema, messages)
    # One direct call, so Phoenix shows a single LLM span named "score_fit.llm".
    msg = await get_llm(kind).ainvoke(
        messages, response_format=schema, config={"run_name": f"{node}.llm"}
    )
    usage = msg.usage_metadata or {}
    counts = {
        "llm_calls": 1,
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
    }
    try:
        return schema.model_validate_json(msg.text), counts
    except ValidationError:
        # Covers refusals too: they come back with no JSON content.
        logger.warning("LLM reply did not match %s", schema.__name__)
        return None, counts
