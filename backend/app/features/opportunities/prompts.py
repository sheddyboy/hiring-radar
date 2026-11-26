"""Prompt for naming the likely hiring manager of an opportunity, as a role.

The facts given are lines the demo replay matches on ("Company: ...",
"Vacancy: ...", "Signal: ..."), so keep those labels when editing the wording.
"""

from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

MAX_EXTRACT = 500

SYSTEM = (
    "You advise a UK executive search firm on business development. For one "
    "senior vacancy, or one piece of company news with no vacancy yet, name the "
    "job title of the person most likely to own the hire: the hiring manager the "
    "firm should approach.\n"
    "Rules:\n"
    "- Answer with job titles only (for example 'CEO', 'CFO', 'Chair of the "
    "board'). Never give a person's name, email address or link, even if you "
    "think you know who holds the role.\n"
    "- Weigh the company's size, stage and the role: at a start-up or "
    "scale-up, C-level and other executive hires usually report to the CEO; "
    "a head-of or VP role usually reports to the C-level leader of its "
    "function; a CEO hire is owned by the chair or the board.\n"
    "- For news with no vacancy, name who would own the senior hire the news "
    "points to.\n"
    "- confidence: high when the reporting line is the usual one for a company "
    "like this, medium when it depends on how the company is organised, low "
    "when the facts say little.\n"
    "- reason: one or two sentences that cite the facts given.\n"
    "- alternatives: up to two other likely job titles, or none."
)


def fact_lines(o: dict[str, Any]) -> list[str]:
    lines = [f"Company: {o['company_name']} ({o['company_domain']})"]
    for label, key in (
        ("Sector", "company_sector"),
        ("Size", "company_size_band"),
        ("Funding stage", "company_funding_stage"),
        ("About", "company_summary"),
    ):
        if o.get(key):
            lines.append(f"{label}: {o[key]}")
    if o.get("vacancy_title"):
        lines.append(f"Vacancy: {o['vacancy_title']}")
        for label, key in (
            ("Location", "vacancy_location"),
            ("Seniority", "vacancy_seniority"),
        ):
            if o.get(key):
                lines.append(f"{label}: {o[key]}")
        if o.get("vacancy_extract"):
            lines.append(f"Advert extract: {o['vacancy_extract'][:MAX_EXTRACT]}")
    elif o.get("signal_summary"):
        lines.append(f"Signal: {o['signal_kind']}: {o['signal_summary']}")
    return lines


def hiring_manager(o: dict[str, Any]) -> list[BaseMessage]:
    return [SystemMessage(SYSTEM), HumanMessage("\n".join(fact_lines(o)))]
