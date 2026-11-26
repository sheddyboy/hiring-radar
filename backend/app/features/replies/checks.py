"""Checks on the model's classification of a reply. Pure.

A reply the checks reject is saved unclassified ("choose a class"); a bad
return date or referral role is dropped alone. The referral role must read
as a job title (it holds a title word), so a person's name never lands in it.
"""

from datetime import date, timedelta
from typing import Any

from app.features.candidates.checks import has_contact_details
from app.features.opportunities.checks import clean_role
from app.features.replies.shapes import ReplyClass

MAX_TEXT = 300
MAX_RETURN_DAYS = 60
TITLE_WORDS = {
    "chief", "head", "director", "vp", "vice", "president", "officer", "manager",
    "lead", "founder", "cofounder", "co-founder", "chair", "partner", "ceo",
    "cfo", "coo", "cto", "cro", "cpo", "cmo", "chro", "finance", "financial",
    "operations", "operating", "people", "talent", "hr", "recruitment",
    "assistant", "secretary", "board", "executive", "controller", "treasurer",
}  # fmt: skip


def usable_text(text: str) -> str | None:
    text = " ".join(text.split())
    if not text or len(text) > MAX_TEXT or has_contact_details(text):
        return None
    return text


def checked_return(value: str | None, received_on: date) -> date | None:
    if not value:
        return None
    try:
        day = date.fromisoformat(value.strip())
    except ValueError:
        return None
    if day < received_on or day > received_on + timedelta(days=MAX_RETURN_DAYS):
        return None
    return day


def checked_role(value: str | None) -> str | None:
    role = clean_role(value) if value else None
    if role is None:
        return None
    words = {w.strip(".,()").lower() for w in role.split()}
    return role if words & TITLE_WORDS else None


def checked_class(reply: ReplyClass, received_on: date) -> dict[str, Any] | None:
    # The values to save, or None when the classification cannot be used.
    reason = usable_text(reply.reason)
    next_step = usable_text(reply.next_step)
    if reason is None or next_step is None:
        return None
    ooo = reply.reply_class == "out_of_office"
    referral = reply.reply_class == "referral"
    return {
        "class": reply.reply_class,
        "confidence": reply.confidence,
        "reason": reason,
        "next_step": next_step,
        "return_on": checked_return(reply.return_on, received_on) if ooo else None,
        "referral_role": checked_role(reply.referral_role) if referral else None,
    }
