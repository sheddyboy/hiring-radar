"""Turn a project brief into one Exa Webset search: query, criteria, enrichments.

Criteria (at most 5) are Exa's first filter; it checks them against its own
company profile only, so they are never treated as verification. The facts we
store come from enrichments, which cite outside sources, and our own gates.
"""

import re
from typing import Any

from app.config import get_settings
from app.features.companies.discovery import prompts
from app.features.companies.discovery.shapes import ExaPlan, PlannedCriterion
from app.integrations.llm import call_llm

MAX_CRITERIA = 5
MAX_CRITERION_CHARS = 1000

FUNDING_STAGES = (
    "Seed",
    "Series A",
    "Series B",
    "Series C",
    "Series D",
    "Series E or later",
    "Private equity backed",
    "Acquired",
    "Public",
    "Bootstrapped",
    "Unknown",
)
OWNERSHIP = (
    "Independent",
    "Subsidiary or acquired",
    "Private equity backed",
    "Public",
    "Unknown",
)

# Fixed in code, not made by the LLM, so every webset item has the same facts.
# Keys travel as enrichment metadata, so results map back by key. LinkedIn
# never counts as a source (PLAN.md), and Exa often cites only LinkedIn for
# HQ and headcount (26b live check), so those ask for other sources.
NOT_LINKEDIN = (
    ", taken from the company's own website, press coverage or company "
    "registry filings, not from LinkedIn"
)
ENRICHMENTS: dict[str, dict[str, Any]] = {
    "funding_stage": {
        "description": "Latest equity funding stage of the company",
        "format": "options",
        "options": [{"label": s} for s in FUNDING_STAGES],
    },
    "funding_date": {
        "description": "Date the company announced its latest equity funding round",
        "format": "date",
    },
    "employees": {
        "description": "Current number of employees (best estimate)" + NOT_LINKEDIN,
        "format": "number",
    },
    "hq_city": {
        "description": "City of the company's headquarters" + NOT_LINKEDIN,
        "format": "text",
    },
    "hq_country": {
        "description": "Country of the company's headquarters and main base"
        + NOT_LINKEDIN,
        "format": "text",
    },
    "ownership": {
        "description": "Who owns the company today: independent, a subsidiary or "
        "acquired by another company, private equity backed, or publicly listed",
        "format": "options",
        "options": [{"label": s} for s in OWNERSHIP],
    },
    "careers_url": {
        "description": "URL of the company's own careers or jobs page",
        "format": "url",
    },
    "operating_countries": {
        "description": "Countries the company operates in, comma separated"
        + NOT_LINKEDIN,
        "format": "text",
    },
}


def enrichment_specs() -> list[dict[str, Any]]:
    return [{**spec, "metadata": {"key": key}} for key, spec in ENRICHMENTS.items()]


def clean_plan(plan: ExaPlan) -> ExaPlan | None:
    # Exa takes at most 5 criteria of at most 1000 characters each.
    query = plan.query.strip()
    if not query:
        return None
    criteria = [
        PlannedCriterion(
            description=c.description.strip()[:MAX_CRITERION_CHARS], checks=c.checks
        )
        for c in plan.criteria
        if c.description.strip()
    ][:MAX_CRITERIA]
    return ExaPlan(query=query, criteria=criteria)


# Project fields an `other` rule may come from. The LLM turns words in the
# description ("growing fast") into growth rules despite the prompt, and every
# rule filters companies out (26e live check: 1 found of 196 analysed), so an
# `other` rule with none of these listed is dropped. hq, sector, size and
# funding rules may come from the description when their fields are empty, and
# the independence rule is implied for scale-ups (26b design), so they stay.
OTHER_RULE_SOURCES = ("growth_signals", "competitors", "keywords")


def drop_unlisted(plan: ExaPlan, criteria: dict[str, Any]) -> tuple[ExaPlan, int]:
    # Returns the plan without rules the project gave no field for, and how
    # many were dropped.
    if any(criteria.get(field) for field in OTHER_RULE_SOURCES):
        return plan, 0
    kept = [c for c in plan.criteria if c.checks != "other"]
    return plan.model_copy(update={"criteria": kept}), len(plan.criteria) - len(kept)


# "..., and is not primarily a pharma company": the exclusion clause the
# prompt allows only when the project lists companies to exclude. The LLM
# copied the prompt's example into every plan (25 Nov review, finding 3).
EXCLUSION_CLAUSE = re.compile(
    r",?\s+(?:and|but)\s+(?:is\s+)?not\s+[^.;]*", re.IGNORECASE
)


def strip_unasked_exclusions(
    plan: ExaPlan, criteria: dict[str, Any]
) -> tuple[ExaPlan, int]:
    # With no exclude keywords, removes "and is not ..." from the sector rule;
    # returns the plan and how many rules lost a clause.
    if criteria.get("exclude_keywords"):
        return plan, 0
    kept: list[PlannedCriterion] = []
    stripped = 0
    for c in plan.criteria:
        # Only the sector rule may carry one; the ownership rule rightly says
        # "and is not a subsidiary".
        if c.checks != "sector":
            kept.append(c)
            continue
        text = EXCLUSION_CLAUSE.sub("", c.description).strip()
        if text != c.description.strip():
            stripped += 1
            text = text if text.endswith(".") else f"{text}."
        kept.append(PlannedCriterion(description=text, checks=c.checks))
    return plan.model_copy(update={"criteria": kept}), stripped


def fallback_plan(criteria: dict[str, Any]) -> ExaPlan:
    # With no usable LLM reply, Exa derives criteria from the description.
    return ExaPlan(query=criteria["description"], criteria=[])


async def compile_plan(criteria: dict[str, Any]) -> tuple[ExaPlan, dict[str, int]]:
    # Returns the plan and LLM usage; never fails the run on a bad reply.
    years = get_settings().exa_funding_recent_years
    messages = prompts.plan(criteria, years)
    result, usage = await call_llm("discovery_plan", "fast", ExaPlan, messages)
    plan = clean_plan(result) if result else None
    if plan is None:
        return fallback_plan(criteria), {**usage, "plan_fallback": 1}
    plan, dropped = drop_unlisted(plan, criteria)
    if dropped:
        usage = {**usage, "plan_rules_dropped": dropped}
    plan, stripped = strip_unasked_exclusions(plan, criteria)
    if stripped:
        usage = {**usage, "plan_exclusions_stripped": stripped}
    return plan, usage


def search_body(
    plan: ExaPlan, count: int, exclude: list[dict[str, str]]
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "query": plan.query,
        "count": count,
        "entity": {"type": "company"},
    }
    if plan.criteria:
        body["criteria"] = [{"description": c.description} for c in plan.criteria]
    if exclude:
        body["exclude"] = exclude
    return body
