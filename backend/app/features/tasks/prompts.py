"""Prompt for a follow-up email, reusing the first email's numbered facts.

The replay matches on the "Company:", "Vacancy:" and "Follow-up:" lines and
reads the "[F1] ..." fact lines, so keep those labels when editing.
"""

from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from app.features.outreach.prompts import fact_lines

SYSTEM = (
    "You write short follow-up emails for a UK executive search firm. An "
    "earlier email presented an anonymised candidate to a company's likely "
    "hiring manager and has had no reply.\n"
    "Rules:\n"
    "- Use only the numbered facts given. Do not add numbers, dates, names, "
    "funding, growth or plans that are not in a fact.\n"
    "- Under 90 words. Polite, brief, no pressure, no guilt; British English.\n"
    "- Plain punctuation: commas and full stops, no dashes as separators.\n"
    "- Do not repeat the earlier emails. Follow-up 1: add one new angle from "
    "the facts they did not use (a news item or another candidate "
    "achievement). Follow-up 2: a short last note that leaves the door open.\n"
    "- Never name the candidate or their employer.\n"
    "- Address the contact by first name if a contact fact is given, else "
    "open with 'Hello,'.\n"
    "- No links, attachments, phone numbers, email addresses or placeholders.\n"
    "- Sign off as the sender.\n"
    "- subject: repeat the earlier subject.\n"
    "- claims: every factual statement in the email, each with the ids of the "
    "facts it rests on."
)


def follow_up_draft(
    opportunity: dict[str, Any],
    facts: list[dict[str, str]],
    step: int,
    earlier: list[dict[str, Any]],
) -> list[BaseMessage]:
    header = [
        f"Company: {opportunity['company_name']} ({opportunity['company_domain']})"
    ]
    if opportunity.get("vacancy_title"):
        header.append(f"Vacancy: {opportunity['vacancy_title']}")
    header.append(f"Follow-up: {step}")
    context = [f"--- Sent {m['sent_on']}\n{m['body']}" for m in earlier]
    body = "\n".join(
        [
            *header,
            "",
            "Facts:",
            *fact_lines(facts),
            "",
            "Earlier emails (context only, not facts; do not repeat them):",
            *context,
        ]
    )
    return [SystemMessage(SYSTEM), HumanMessage(body)]
