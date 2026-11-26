"""Rules that shortlist candidates for an opportunity before the LLM picks.

Pure functions. A candidate scores for sectors it shares with the company and
the project, for being at or near the role's level, and for title words it
shares with the role (with executive short forms, so "CFO" meets "Chief
Financial Officer"). The top SHORTLIST go to the model, so the prompt and its
cost stay flat as the pool grows.
"""

from typing import Any

from app.features.vacancies.matching import LEVELS
from app.integrations.contacts.titles import words

SHORTLIST = 10
# A role with no vacancy (a news lead) is treated as a director-level hire.
DEFAULT_LEVEL = "director"


def level(value: str | None) -> int:
    return LEVELS.index(value) if value in LEVELS else LEVELS.index(DEFAULT_LEVEL)


def target_of(opportunity: dict[str, Any], project_sectors: list[str]) -> dict:
    # What candidates are compared with: the role's words and level, and the
    # sector words of the company and the project.
    sector_text = " ".join([opportunity.get("company_sector") or "", *project_sectors])
    return {
        "title_words": words(opportunity.get("vacancy_title") or ""),
        "level": level(opportunity.get("vacancy_seniority")),
        "sector_words": words(sector_text),
    }


def score(candidate: dict[str, Any], target: dict[str, Any]) -> int:
    sectors = words(" ".join(candidate["sectors"]))
    points = 3 * len(sectors & target["sector_words"])
    gap = level(candidate["seniority"]) - target["level"]
    points += 2 if gap >= 0 else 1 if gap == -1 else 0
    title = words(f"{candidate['current_title']} {candidate['headline']}")
    points += 2 * len(title & target["title_words"])
    return points


def shortlist(
    candidates: list[dict[str, Any]], target: dict[str, Any], limit: int = SHORTLIST
) -> list[dict[str, Any]]:
    # Active candidates only, best first; ties keep the list's order.
    active = [c for c in candidates if c["status"] == "active"]
    ranked = sorted(active, key=lambda c: score(c, target), reverse=True)
    return ranked[:limit]
