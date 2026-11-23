"""LLM output shapes for news signals. OpenAI strict structured outputs need
every field required. The date is not asked for: it comes from the article."""

from typing import Literal

from pydantic import BaseModel

SignalKind = Literal[
    "funding",
    "expansion",
    "leadership_hire",
    "acquisition",
    "product_launch",
    "headcount_growth",
    "restructuring",
    "other",
]


class Signal(BaseModel):
    kind: SignalKind
    summary: str  # one short sentence
    source_url: str
    quote: str


class SignalList(BaseModel):
    signals: list[Signal]


class ArticleMatch(BaseModel):
    url: str
    same_company: bool
    reason: str  # one short sentence, for the trace


class ArticleMatches(BaseModel):
    articles: list[ArticleMatch]
