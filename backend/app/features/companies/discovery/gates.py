"""Discovery's own checks on Exa candidates. Pure: no I/O.

Exa's criteria verdicts only reflect its own company profile, and Exa
sometimes contradicts itself (a funding criterion passes while the funding
enrichment says private equity). A disagreement becomes a review flag and the
field stays blank; it is never saved as fact.
"""

import re
from datetime import date
from typing import Any

from app.features.companies.discovery.items import iso
from app.features.companies.domains import domain_from_url
from app.features.companies.sources import BLOCKED_DOMAINS

DETAIL_CHARS = 200
# Stages that are not a venture round, so never "Series A to C".
NOT_VENTURE = {"private equity backed", "acquired", "public", "bootstrapped"}
NOT_INDEPENDENT = {"subsidiary or acquired", "private equity backed", "public"}
# Project ownership values each Exa ownership answer allows.
OWNERSHIP_ALLOWS = {
    "independent": {"founder_owned", "vc_backed"},
    "subsidiary or acquired": {"subsidiary"},
    "private equity backed": {"pe_backed"},
    "public": {"public"},
}
UK_NAMES = {
    "uk",
    "u.k.",
    "united kingdom",
    "great britain",
    "britain",
    "gb",
    "england",
    "scotland",
    "wales",
    "northern ireland",
}
# Profile headcounts lag, so only a wide gap is a conflict.
SIZE_RATIO = 2.5
# A headcount this far outside the project's size range still passes.
SIZE_SLACK = 0.2
# The field each conflict leaves blank.
BLANKS = {
    "funding_stage_conflict": "funding_stage",
    "funding_date_conflict": "funding_date",
    "hq_conflict": "hq_location",
    "size_conflict": "size_band",
}


def keyword_hit(text: str, keywords: list[str]) -> str | None:
    # Whole words and phrases only: "pharma" matches "a pharma company", not
    # "an online pharmacy".
    for keyword in keywords:
        word = keyword.strip()
        if word and re.search(
            rf"(?<![a-z0-9]){re.escape(word.lower())}(?![a-z0-9])", text.lower()
        ):
            return word
    return None


def is_blocked(url: str) -> bool:
    return domain_from_url(url) in BLOCKED_DOMAINS


def keep_sourced(
    facts: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    # Drops references on blocked sites (LinkedIn, funding databases, people
    # data), then facts left with none. Returns kept facts and dropped keys.
    kept: dict[str, dict[str, Any]] = {}
    dropped: list[str] = []
    for key, found in facts.items():
        refs = [u for u in found["refs"] if not is_blocked(u)]
        if refs:
            kept[key] = {**found, "refs": refs}
        else:
            dropped.append(key)
    return kept, dropped


def country(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip().lower()
    return "united kingdom" if text in UK_NAMES else text


def flag(
    code: str, detail: str, values: dict[str, Any], source_urls: list[str]
) -> dict[str, Any]:
    return {
        "code": code,
        "detail": detail[:DETAIL_CHARS],
        "values": {k: iso(v) for k, v in values.items()},
        "source_urls": sorted(set(source_urls)),
    }


def passed(candidate: dict[str, Any], checks: str) -> dict[str, Any] | None:
    return next(
        (
            v
            for v in candidate["verdicts"]
            if v["checks"] == checks and v["satisfied"] == "yes"
        ),
        None,
    )


def size_range(sizes: list[str]) -> tuple[int, int] | None:
    # "50-500", "51-200 employees", "1000+" -> overall (low, high).
    numbers = [int(n) for s in sizes for n in re.findall(r"\d+", s.replace(",", ""))]
    if not numbers:
        return None
    high = max(numbers)
    if any("+" in s for s in sizes):
        high = 10**9
    return min(numbers), high


SERIES_RE = re.compile(
    r"series\s+([a-e])(?:\s*(?:to|-|\u2013|and)\s*(?:series\s+)?([a-e]))?"
)


def wanted_rounds(wanted: list[str]) -> set[str]:
    # "Series A to C", "Series B", "Seed" -> {"a", "b", "c"}, {"b"}, {"seed"}.
    rounds: set[str] = set()
    for text in (w.lower() for w in wanted):
        for first, last in SERIES_RE.findall(text):
            rounds.update(chr(c) for c in range(ord(first), ord(last or first) + 1))
        if "seed" in text:
            rounds.add("seed")
    return rounds


def stage_allowed(stage: str, wanted: list[str]) -> bool:
    # Only judged when both sides name a seed or lettered round.
    rounds = wanted_rounds(wanted)
    match = SERIES_RE.search(stage.lower())
    value = match.group(1) if match else ("seed" if "seed" in stage.lower() else None)
    return not rounds or value is None or value in rounds


def years_before(today: date, years: int) -> date:
    return date(today.year - years, today.month, min(today.day, 28))


def funding_flags(
    candidate: dict[str, Any], criteria: dict[str, Any], today: date, years: int
) -> list[dict[str, Any]]:
    flags: list[dict[str, Any]] = []
    verdict = passed(candidate, "funding")
    facts = candidate["facts"]
    stage = facts.get("funding_stage")
    if verdict and stage:
        value = str(stage["value"]).lower()
        wanted = criteria.get("funding_stages") or []
        if value in NOT_VENTURE or not stage_allowed(value, wanted):
            flags.append(
                flag(
                    "funding_stage_conflict",
                    f"Exa's funding check passed, but its funding stage is "
                    f"{stage['value']}",
                    {
                        "exa_check": verdict["reasoning"],
                        "funding_stage": stage["value"],
                    },
                    verdict["refs"] + stage["refs"],
                )
            )
    when = facts.get("funding_date")
    if when:
        oldest = years_before(today, years)
        if when["value"] > today:
            flags.append(
                flag(
                    "funding_date_conflict",
                    "The latest funding date is in the future",
                    {"funding_date": when["value"]},
                    when["refs"],
                )
            )
        elif verdict and when["value"] < oldest:
            flags.append(
                flag(
                    "funding_date_conflict",
                    f"Exa's funding check passed, but the latest round is dated "
                    f"{when['value'].isoformat()}",
                    {"exa_check": verdict["reasoning"], "funding_date": when["value"]},
                    verdict["refs"] + when["refs"],
                )
            )
    return flags


def hq_flags(candidate: dict[str, Any], criteria: dict[str, Any]) -> list[dict]:
    fact = candidate["facts"].get("hq_country")
    profile = country(candidate["profile"]["hq_country"])
    stated = country(fact["value"]) if fact else None
    refs = fact["refs"] if fact else []
    if stated and profile and stated != profile:
        return [
            flag(
                "hq_conflict",
                f"Exa's profile puts the HQ in {candidate['profile']['hq_country']}, "
                f"its HQ enrichment in {fact['value']}",
                {"profile": candidate["profile"]["hq_country"], "hq_country": stated},
                refs,
            )
        ]
    wanted = {country(c) for c in criteria.get("locations") or []}
    actual = stated or profile
    if wanted and actual and actual not in wanted:
        return [
            flag(
                "hq_conflict",
                f"HQ country {actual} is not one of the project's locations",
                {"hq_country": actual, "locations": sorted(w for w in wanted if w)},
                refs,
            )
        ]
    return []


def size_flags(candidate: dict[str, Any], criteria: dict[str, Any]) -> list[dict]:
    fact = candidate["facts"].get("employees")
    if not fact:
        return []
    employees = fact["value"]
    profile = candidate["profile"]["employees"]
    if profile and max(employees, profile) > SIZE_RATIO * min(employees, profile):
        return [
            flag(
                "size_conflict",
                f"Exa's profile says {profile} staff, its headcount enrichment "
                f"{employees}",
                {"profile": profile, "employees": employees},
                fact["refs"],
            )
        ]
    bounds = size_range(criteria.get("company_sizes") or [])
    if bounds:
        low, high = bounds
        if employees < low * (1 - SIZE_SLACK) or employees > high * (1 + SIZE_SLACK):
            return [
                flag(
                    "size_conflict",
                    f"{employees} staff is outside the project's company sizes",
                    {
                        "employees": employees,
                        "company_sizes": criteria["company_sizes"],
                    },
                    fact["refs"],
                )
            ]
    return []


def ownership_flags(candidate: dict[str, Any], criteria: dict[str, Any]) -> list[dict]:
    fact = candidate["facts"].get("ownership")
    if not fact:
        return []
    value = str(fact["value"]).lower()
    verdict = passed(candidate, "ownership")
    wanted = set(criteria.get("ownership") or [])
    allowed = OWNERSHIP_ALLOWS.get(value)
    contradicts = verdict and value in NOT_INDEPENDENT
    off_list = wanted and allowed is not None and not (allowed & wanted)
    if not (contradicts or off_list):
        return []
    refs = fact["refs"] + (verdict["refs"] if verdict else [])
    values: dict[str, Any] = {"ownership": fact["value"]}
    if verdict:
        values["exa_check"] = verdict["reasoning"]
    return [
        flag(
            "ownership_conflict",
            f"Ownership is {fact['value']}, which the project's ownership rule "
            "does not allow",
            values,
            refs,
        )
    ]


def unclear_flags(candidate: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        flag(
            f"unclear_{v['checks']}",
            f"Exa could not tell: {v['criterion']}",
            {"exa_check": v["reasoning"]},
            v["refs"],
        )
        for v in candidate["verdicts"]
        if v["satisfied"] == "unclear"
    ]


def conflict_flags(
    candidate: dict[str, Any], criteria: dict[str, Any], today: date, years: int
) -> list[dict[str, Any]]:
    # Run on facts already filtered by keep_sourced.
    return [
        *funding_flags(candidate, criteria, today, years),
        *hq_flags(candidate, criteria),
        *size_flags(candidate, criteria),
        *ownership_flags(candidate, criteria),
        *unclear_flags(candidate),
    ]


def blanked_fields(flags: list[dict[str, Any]]) -> set[str]:
    return {BLANKS[f["code"]] for f in flags if f["code"] in BLANKS}
