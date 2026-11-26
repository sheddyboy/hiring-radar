"""Prompt for picking the candidate an opportunity's outreach leads with.

The replay matches on the "Company:" and "Vacancy:" lines and on the
"[C1] headline" lines, so keep those labels when editing the wording.
"""

from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from app.features.opportunities.prompts import fact_lines

SYSTEM = (
    "You advise a UK executive search firm. Its consultants open conversations "
    "with a hiring manager by presenting one relevant, anonymised candidate. "
    "From the shortlist, pick the candidate whose profile would most interest "
    "the hiring manager for this role or this news.\n"
    "Rules:\n"
    "- Use only the profiles given. Answer with the candidate's key (C1, C2...).\n"
    "- score: 0 to 100, how strongly the profile supports the approach.\n"
    "- reasons: two or three short sentences, each tying a fact in the profile "
    "to the role, the company or the news. Never invent names, employers or "
    "contact details.\n"
    "- runner_up: another key worth considering, or an empty string."
)


def candidate_lines(shortlist: list[dict[str, Any]]) -> list[str]:
    lines = []
    for n, c in enumerate(shortlist, start=1):
        sectors = ", ".join(c["sectors"]) or "none listed"
        achievements = "; ".join(c["achievements"]) or "none listed"
        lines.append(
            f"[C{n}] {c['headline']} | {c['current_title']} | {c['seniority']} | "
            f"sectors: {sectors} | achievements: {achievements}"
        )
    return lines


def candidate_match(
    opportunity: dict[str, Any], shortlist: list[dict[str, Any]]
) -> list[BaseMessage]:
    facts = fact_lines(opportunity)
    if opportunity.get("hiring_manager_role"):
        facts.append(f"Likely hiring manager: {opportunity['hiring_manager_role']}")
    body = "\n".join([*facts, "", "Shortlist:", *candidate_lines(shortlist)])
    return [SystemMessage(SYSTEM), HumanMessage(body)]
