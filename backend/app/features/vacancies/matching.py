"""Rule matching for vacancies: seniority from the title, and a free filter that
keeps clearly irrelevant roles away from the LLM. No location rules, and the
only title rules are excluded words and target roles skipping the level check:
"UK" against "London" or "CFO" against "Chief Financial Officer" needs the LLM."""

import re
from typing import Any

# Lowest to highest.
LEVELS = ("junior", "mid", "senior", "director", "vp", "executive")

# Checked in order, so "Vice President" is vp before "president" makes it
# executive, and "Managing Director" is executive before "director".
KEYWORDS = [
    ("vp", r"\b(vp|svp|evp|avp|vice[- ]president)\b"),
    # "CEO Office" roles work for the CEO; they are not C-level themselves.
    (
        "executive",
        r"\b(chief|c[a-z]o(?!\s+office)|ciso|chro|president|managing director"
        r"|founder)\b",
    ),
    ("director", r"\b(director|head)\b"),
    ("senior", r"\b(senior|sr|lead|principal|staff)\b"),
    (
        "junior",
        r"\b(junior|jr|graduate|grad|intern|internship|trainee|apprentice\w*"
        r"|entry[- ]level|working student|placement)\b",
    ),
    ("mid", r"\b(mid|mid[- ]level|intermediate)\b"),
]
PATTERNS = [(level, re.compile(pattern, re.I)) for level, pattern in KEYWORDS]
# Words consultants use for levels that never appear as job titles. Not used on
# titles: "Account Executive" is not a C-level role.
CRITERIA_EXECUTIVE = re.compile(r"\b(c-suite|c-level|cxo|executive|exec|board)\b", re.I)


def level_keyword(text: str) -> str | None:
    for level, pattern in PATTERNS:
        if pattern.search(text):
            return level
    return None


def seniority(title: str) -> str:
    # Titles with no level word ("Software Engineer") count as mid.
    return level_keyword(title) or "mid"


def allowed_levels(criteria: dict[str, Any]) -> set[str]:
    # The lowest level the project names, and everything above it, so asking
    # for "Director" still surfaces VP and C-level roles. Nothing named (or
    # nothing recognised) means every level except junior.
    named = []
    for text in criteria.get("seniority_levels") or []:
        level = level_keyword(text)
        if level is None and CRITERIA_EXECUTIVE.search(text):
            level = "executive"
        if level is not None:
            named.append(LEVELS.index(level))
    lowest = min(named) if named else LEVELS.index("mid")
    return set(LEVELS[lowest:])


def title_match(title: str, keywords: list[str]) -> str | None:
    # The first keyword the title contains as a whole word or phrase, so
    # "Sales" matches "Head of Sales" but not "Salesforce Admin".
    for keyword in keywords:
        word = keyword.strip()
        if word and re.search(rf"(?<!\w){re.escape(word)}(?!\w)", title, re.I):
            return word
    return None


def rule_reason(
    vacancy: dict[str, Any], allowed: set[str], criteria: dict[str, Any]
) -> str | None:
    # Why the rules keep a role from scoring, or None when it passes. An
    # unknown workplace model passes and is left to the LLM.
    if vacancy["status"] != "verified_live" and not (
        vacancy.get("source") == "search"
        and vacancy["status"] in ("possibly_live", "unverified")
    ):
        # Search roles are scored unconfirmed (slice 19); nothing else is.
        return "Not live"
    if vacancy["is_agency_ad"]:
        return "Agency advert"
    level = vacancy["seniority"] or seniority(vacancy["title"])
    # A title naming a target role skips the level check: "Engineering
    # Manager" has no level word, so it reads as mid. Excluded words still win.
    targeted = title_match(vacancy["title"], criteria.get("target_roles") or [])
    if level not in allowed and not targeted:
        return f"Seniority {level} is below the project's levels"
    keyword = title_match(vacancy["title"], criteria.get("exclude_role_keywords") or [])
    if keyword:
        return f'Title matches excluded "{keyword}"'
    wanted = criteria.get("workplace_models") or []
    model = vacancy.get("workplace_model")
    if wanted and model and model not in wanted:
        return f"Workplace model {model} is not one the project wants"
    return None
