"""The stop rules for follow-ups, in one place. Pure.

`stop_reason(state)` says whether an opportunity's follow-ups must stop and
why, first match wins. `stops.gather_state` builds the state from the
database; slice 34 (reply classification) calls the same code. Details name
the company at most, never a person.
"""

from typing import Any

from app.features.contacts.blocking import BLOCKED_TEXT

# Emails a company may receive in TOUCH_WINDOW_DAYS, across all opportunities.
MAX_TOUCHES = 3
TOUCH_WINDOW_DAYS = 30
# A reply on another opportunity at the company within this many days stops
# this one too: one conversation per company.
COMPANY_REPLY_DAYS = 30

STOP_TEXT = {
    "unsubscribed": "The contact asked not to be emailed again",
    "replied": "They replied",
    "opportunity_closed": "The opportunity is closed",
    "role_closed": "The role has closed",
}


def stop_reason(state: dict[str, Any]) -> tuple[str, str] | None:
    company = state.get("company_name") or "The company"
    if state.get("unsubscribed"):
        return "unsubscribed", STOP_TEXT["unsubscribed"]
    if state.get("replied"):
        return "replied", STOP_TEXT["replied"]
    if state.get("company_replied"):
        return "company_replied", f"Someone at {company} replied on another lead"
    blocking = state.get("blocking")
    if blocking in BLOCKED_TEXT:
        return blocking, BLOCKED_TEXT[blocking]
    if state.get("client") == "client":
        return "client", f"{company} is now a client"
    if state.get("client") == "live_assignment":
        return "live_assignment", f"{company} is now a live assignment"
    if state.get("stage") in ("won", "lost"):
        return "opportunity_closed", f"The opportunity is {state['stage']}"
    if state.get("vacancy_status") == "closed":
        return "role_closed", STOP_TEXT["role_closed"]
    if state.get("company_touches", 0) >= MAX_TOUCHES:
        return (
            "touch_limit",
            f"{company} has had {MAX_TOUCHES} emails in {TOUCH_WINDOW_DAYS} days",
        )
    return None
