"""The LLM's structured reply when picking a candidate for an opportunity."""

from pydantic import BaseModel


class CandidatePick(BaseModel):
    candidate: str  # the key it was shown, e.g. "C2"
    score: int  # 0 to 100: how strongly this profile supports the outreach
    reasons: list[str]  # two or three short reasons tied to the role
    runner_up: str  # another key, or "" when none comes close
