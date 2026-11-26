"""The LLM's structured answer for a pasted reply."""

from typing import Literal

from pydantic import BaseModel

ReplyClassName = Literal[
    "interested",
    "meeting",
    "not_now",
    "not_interested",
    "referral",
    "out_of_office",
    "unsubscribe",
]


class ReplyClass(BaseModel):
    reply_class: ReplyClassName
    confidence: Literal["high", "medium", "low"]
    reason: str  # one sentence, no contact details
    next_step: str  # what the consultant should do next
    return_on: str | None = None  # YYYY-MM-DD, out of office only
    referral_role: str | None = None  # a job title, never a name
