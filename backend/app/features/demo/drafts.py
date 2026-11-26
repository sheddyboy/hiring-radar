"""Recorded outreach drafts for the demo, completed from the facts at hand.

A recorded draft holds its middle paragraphs and, for each claim, a snippet of
the fact it rests on. The greeting (the contact's first name, or "Hello,"),
the sign-off and the fact ids come from the facts given, so the same recording
fits whether or not a contact is linked. Used by the seed and the replay.
"""

from typing import Any


def fact_text(facts: list[dict[str, str]], prefix: str) -> str | None:
    for f in facts:
        if f["text"].startswith(prefix):
            return f["text"][len(prefix) :]
    return None


def cite(facts: list[dict[str, str]], snippet: str) -> list[str]:
    # The id of the first fact holding the snippet, ignoring case.
    for f in facts:
        if snippet.lower() in f["text"].lower():
            return [f["id"]]
    return []


def compose(facts: list[dict[str, str]], item: dict[str, Any]) -> dict[str, Any]:
    contact = fact_text(facts, "Addressed to: ")
    greeting = f"Hello {contact.split(',')[0]}," if contact else "Hello,"
    sender = fact_text(facts, "From: ") or ""
    body = "\n\n".join([greeting, item["middle"], sender]).strip()
    claims = [
        {"text": c["text"], "facts": cite(facts, c["fact"])} for c in item["claims"]
    ]
    return {"subject": item["subject"], "body": body, "claims": claims}
