"""The query and system prompt of a research Agent run."""

from typing import Any

SYSTEM_PROMPT = (
    "You research one company for a UK executive search firm "
    "looking for companies that may need senior leaders. Prefer the company's "
    "own website, its press releases, reputable news and company registry "
    "filings. Never use LinkedIn, Crunchbase, PitchBook, Dealroom, ZoomInfo or "
    "other people-data or funding databases as sources. Every list item needs "
    "the URL of the page it came from. Never name people anywhere in the "
    "note: describe them by role only (for example, a new CFO). Never give "
    "emails, phone numbers or personal profile links. Leave a field empty "
    "or null when no source supports it; never guess."
)


def research_query(company: dict[str, Any], criteria: dict[str, Any]) -> str:
    lines = [
        f"Research {company['name']} ({company['domain']}).",
        "Cover ownership, funding, developments and senior leadership changes in "
        "the last 18 months, and signs of senior hiring.",
    ]
    if criteria.get("description"):
        lines.append(f"The brief it was found for: {criteria['description']}")
    roles = criteria.get("target_roles") or []
    if roles:
        lines.append(
            "Say why the company may need these roles now: " + ", ".join(roles) + "."
        )
    return "\n".join(lines)
