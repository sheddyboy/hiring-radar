"""Prompt for a first outreach email led by the picked candidate.

The replay matches on the "Company:" and "Vacancy:" lines and reads the
"[F1] ..." fact lines, so keep those labels when editing the wording.
"""

from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

SYSTEM = (
    "You write first emails for a UK executive search firm. The email goes to "
    "a company's likely hiring manager and opens a conversation by presenting "
    "one relevant, anonymised candidate.\n"
    "Rules:\n"
    "- Use only the numbered facts given. Do not add numbers, dates, names, "
    "funding, growth or plans that are not in a fact.\n"
    "- Under 150 words. Plain, warm and direct; British English; no hype.\n"
    "- Plain punctuation: commas and full stops, no dashes as separators, in "
    "the subject too.\n"
    "- Lead with the candidate and why they fit this role or this news.\n"
    "- Never name the candidate or their employer: describe their career.\n"
    "- Address the contact by first name if a contact fact is given, else "
    "open with 'Hello,'.\n"
    "- No links, attachments, phone numbers, email addresses or placeholders "
    "like [Name].\n"
    "- End by offering a short call, then sign off as the sender.\n"
    "- subject: short and specific, no clickbait.\n"
    "- claims: every factual statement in the email, each with the ids of the "
    "facts it rests on."
)


def fact_lines(facts: list[dict[str, str]]) -> list[str]:
    return [f"[{f['id']}] {f['text']}" for f in facts]


def outreach_draft(
    opportunity: dict[str, Any], facts: list[dict[str, str]]
) -> list[BaseMessage]:
    header = [
        f"Company: {opportunity['company_name']} ({opportunity['company_domain']})"
    ]
    if opportunity.get("vacancy_title"):
        header.append(f"Vacancy: {opportunity['vacancy_title']}")
    body = "\n".join([*header, "", "Facts:", *fact_lines(facts)])
    return [SystemMessage(SYSTEM), HumanMessage(body)]
