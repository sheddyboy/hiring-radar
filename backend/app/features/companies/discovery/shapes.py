"""Shapes of discovery's LLM outputs.

OpenAI strict structured outputs need every field required, so optional values
are nullable without defaults, and ranges are checked in code.
"""

from typing import Literal

from pydantic import BaseModel

# What a criterion checks, so a verdict can be compared with the matching fact.
Checks = Literal["hq", "sector", "funding", "size", "ownership", "other"]


class PlannedCriterion(BaseModel):
    description: str
    checks: Checks


class ExaPlan(BaseModel):
    query: str
    criteria: list[PlannedCriterion]


class ScoredReason(BaseModel):
    reason: str
    evidence_url: str | None


class FitScore(BaseModel):
    domain: str
    score: int
    reasons: list[ScoredReason]


class FitScoreList(BaseModel):
    scores: list[FitScore]
