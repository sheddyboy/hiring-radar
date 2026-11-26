"""Prompt for classifying a pasted reply.

The replay matches on the "Reply:" block, so keep that label when editing.
"""

from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

SYSTEM = (
    "You read replies to emails from a UK executive search firm. The firm "
    "emailed a company's likely hiring manager to present an anonymised "
    "candidate. Classify the reply as exactly one of:\n"
    "- interested: wants to hear more or see the candidate\n"
    "- meeting: agrees to or proposes a call or meeting\n"
    "- not_now: maybe later, wrong timing, revisit in future\n"
    "- not_interested: a clear no\n"
    "- referral: points to someone else to speak to\n"
    "- out_of_office: an automatic away message\n"
    "- unsubscribe: asks not to be contacted again\n"
    "Rules:\n"
    "- confidence: high, medium or low; use low when the reply is ambiguous.\n"
    "- reason: one short sentence on why, in your own words. No names, email "
    "addresses, phone numbers or links.\n"
    "- next_step: one short sentence on what the consultant should do next. "
    "No names or contact details.\n"
    "- return_on: for out_of_office only, the date they are back as "
    "YYYY-MM-DD if the reply states it, else null. The reply was received on "
    "the date given.\n"
    "- referral_role: for referral only, the job title of the person they "
    "point to (for example 'CFO'), never a name; else null."
)


def reply_classify(
    opportunity: dict[str, Any],
    last_email: dict[str, Any] | None,
    body: str,
    received_on: str,
) -> list[BaseMessage]:
    lines = [f"Company: {opportunity['company_name']}"]
    if opportunity.get("vacancy_title"):
        lines.append(f"Role: {opportunity['vacancy_title']}")
    if last_email:
        lines.append(
            f'Our last email: "{last_email["subject"]}", sent {last_email["sent_on"]}'
        )
    lines += [f"Received on: {received_on}", "", "Reply:", body]
    return [SystemMessage(SYSTEM), HumanMessage("\n".join(lines))]
