"""The numbered facts an outreach draft may use, built from what we store.

Pure functions. Each fact is {id, kind, text}; the model cites ids for every
factual sentence, and the checks compare the draft with these texts. Only the
contact's first name goes in, and only when a contact is linked.
"""

from datetime import datetime
from typing import Any

Fact = dict[str, str]


def when(value: datetime | None) -> str:
    return f"{value:%d %b %Y}" if value else "recently"


def joined(*parts: str | None) -> str:
    return ", ".join(p for p in parts if p)


def build_facts(
    opportunity: dict[str, Any],
    signals: list[dict[str, Any]],
    candidate: dict[str, Any] | None,
    contact: dict[str, Any] | None,
    sender: dict[str, str],
) -> list[Fact]:
    found: list[tuple[str, str]] = []
    o = opportunity
    if o.get("vacancy_title"):
        found.append(
            (
                "role",
                f"The role: {joined(o['vacancy_title'], o.get('vacancy_location'))}",
            )
        )
    elif o.get("signal_summary"):
        news = f"News ({when(o.get('signal_published_at'))}): {o['signal_summary']}"
        found.append(("role", news))
    company = joined(
        o.get("company_sector"),
        o.get("company_size_band"),
        o.get("company_funding_stage"),
    )
    found.append(
        ("company", f"{o['company_name']}: {company}" if company else o["company_name"])
    )
    for s in signals:
        if s.get("summary") and s.get("summary") != o.get("signal_summary"):
            found.append(
                ("signal", f"News ({when(s.get('published_at'))}): {s['summary']}")
            )
    if o.get("hiring_manager_role"):
        found.append(
            ("hiring_manager", f"Likely hiring manager: {o['hiring_manager_role']}")
        )
    if candidate:
        found.append(
            (
                "candidate",
                f"Candidate: {candidate['headline']} ({candidate['current_title']})",
            )
        )
        for a in candidate.get("achievements") or []:
            found.append(("achievement", f"Candidate achievement: {a}"))
    if contact:
        first = contact["full_name"].split()[0]
        found.append(("contact", f"Addressed to: {first}, {contact['job_title']}"))
    found.append(("sender", f"From: {sender['name']}, {sender['firm']}"))
    return [
        {"id": f"F{n}", "kind": kind, "text": t} for n, (kind, t) in enumerate(found, 1)
    ]
