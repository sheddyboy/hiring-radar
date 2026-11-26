"""The LLM's structured reply for the likely hiring manager."""

from typing import Literal

from pydantic import BaseModel


class HiringManagerGuess(BaseModel):
    role: str  # a job title, never a name
    reason: str  # one or two sentences citing the facts given
    confidence: Literal["high", "medium", "low"]
    alternatives: list[str]  # up to two other likely job titles
