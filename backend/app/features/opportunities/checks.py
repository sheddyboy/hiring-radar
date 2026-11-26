"""Rules for hiring-manager text: a job title, never a person or a contact.

Used on the LLM's reply and on a consultant's correction, so neither can put an
email address or a link into a field that should only name a role.
"""

import re

from app.integrations.contacts.titles import words

MAX_ROLE_CHARS = 60
MAX_REASON_CHARS = 400

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LINK = re.compile(r"https?://|www\.", re.IGNORECASE)


def has_contact(text: str) -> bool:
    return bool(EMAIL.search(text) or LINK.search(text))


def clean_role(role: str) -> str | None:
    # A trimmed job title, or None when it is empty, too long or a contact.
    role = " ".join(role.split())
    if not role or len(role) > MAX_ROLE_CHARS or has_contact(role):
        return None
    return role


def checked_guess(role: str, reason: str, alternatives: list[str]) -> dict | None:
    # The LLM's reply as column values, or None when the role or reason is not
    # usable (empty, too long, or holding an email or link). Bad alternatives
    # are dropped on their own; at most two are kept.
    role = clean_role(role)
    reason = " ".join(reason.split())
    if role is None or not reason or has_contact(reason):
        return None
    # An alternative that is the main role, or one already kept, under another
    # name ("Chief Executive Officer" beside "CEO") is a repeat, not a choice.
    kept: list[str] = []
    seen = [words(role)]
    for alt in alternatives:
        alt = clean_role(alt)
        if alt and words(alt) not in seen:
            kept.append(alt)
            seen.append(words(alt))
    return {
        "hiring_manager_role": role,
        "hiring_manager_reason": reason[:MAX_REASON_CHARS],
        "hiring_manager_alternatives": kept[:2],
    }
