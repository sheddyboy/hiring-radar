"""The LLM's structured reply for an outreach draft."""

from pydantic import BaseModel


class Claim(BaseModel):
    text: str  # one factual statement from the draft
    facts: list[str]  # the fact ids it rests on, e.g. ["F1", "F5"]


class OutreachDraft(BaseModel):
    subject: str
    body: str
    claims: list[Claim]
