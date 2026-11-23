"""LLM replies in demo replay mode, built from data.json's replay section.

call_llm() answers from here when DEMO_MODE=replay. Replies are matched on what
the prompt names (a role title, a company domain, an article URL), not on its
exact wording, so prompt edits do not break the demo. A node with no replay
gets None, which every caller already treats as a skipped step.
"""

import logging
import re
from typing import Any

from langchain_core.messages import BaseMessage
from pydantic import BaseModel

from app.features.demo.build import dimensions
from app.features.demo.replay_http import data, news_results, refresh_change

logger = logging.getLogger(__name__)

USAGE = {"llm_calls": 1, "input_tokens": 0, "output_tokens": 0}
ROLE_LINE = re.compile(r"^\[(R\d+)\] (.+) at (.+)$", re.MULTILINE)


def prompt_text(messages: list[BaseMessage]) -> str:
    return "\n".join(str(m.content) for m in messages)


def known_role(title: str, company_name: str) -> tuple[dict, dict] | None:
    # A replay new role, else a seeded one, at the named company.
    for c in data()["companies"]:
        if c["name"] != company_name:
            continue
        for v in refresh_change(c).get("new", []) + c["vacancies"]:
            if v["title"] == title:
                return c, v
    return None


def score_relevance(text: str) -> dict[str, Any]:
    scores = []
    for key, title, company_name in ROLE_LINE.findall(text):
        found = known_role(title.strip(), company_name.strip())
        if found is None:
            continue
        c, v = found
        s = next(iter(v["scores"].values()))
        dims = {d["dimension"]: d for d in dimensions(s["score"], v, c)}
        scores.append(
            {"role": key, "score": s["score"], "reasons": [s["why"]]}
            | {
                name: {"score": d["score"], "reason": d["reason"]}
                for name, d in dims.items()
            }
        )
    return {"scores": scores}


def extract_signals(text: str) -> dict[str, Any]:
    signals = []
    for item in data()["replay"]["news"]:
        c = next(c for c in data()["companies"] if c["key"] == item["company"])
        for result in news_results({"query": c["domain"]}):
            if result["url"] in text and result["title"] == item["title"]:
                signals.append(
                    {
                        "kind": item["kind"],
                        "summary": item["title"] + ".",
                        "source_url": result["url"],
                        "quote": item["text"],
                    }
                )
    return {"signals": signals}


def match_articles(text: str) -> dict[str, Any]:
    urls = re.findall(r"^URL: (\S+)", text, re.MULTILINE)
    reason = "Replayed article about this company"
    return {
        "articles": [{"url": u, "same_company": True, "reason": reason} for u in urls]
    }


REPLIES = {
    "score_relevance": score_relevance,
    "extract_signals": extract_signals,
    "match_articles": match_articles,
}


def reply[T: BaseModel](
    node: str, schema: type[T], messages: list[BaseMessage]
) -> tuple[T | None, dict[str, int]]:
    build = REPLIES.get(node)
    if build is None:
        logger.warning("demo replay miss: LLM node %s", node)
        return None, USAGE
    return schema.model_validate(build(prompt_text(messages))), USAGE
