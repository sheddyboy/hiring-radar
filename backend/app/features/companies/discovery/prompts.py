"""Prompt builders for discovery. Each returns a message list."""

from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from app.features.projects.criteria import format_criteria

CONTEXT = (
    "You help a UK executive search firm find companies that "
    "match a business development project. These companies are potential clients "
    "who may need help hiring senior leaders."
)


# Criteria about roles and how people work belong to vacancy matching; as
# Webset criteria they reject almost every company (26b live check).
ROLE_FIELDS = (
    "target_roles",
    "exclude_role_keywords",
    "seniority_levels",
    "workplace_models",
)


def company_criteria(criteria: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in criteria.items() if k not in ROLE_FIELDS}


def plan(criteria: dict[str, Any], recent_years: int) -> list[BaseMessage]:
    return [
        SystemMessage(
            f"{CONTEXT}\n\nTurn the project into one search for Exa Websets, "
            "which finds companies on the web and checks each against criteria.\n"
            "- query: one or two sentences describing the companies wanted, "
            "specific about sector, location, size and stage.\n"
            "- criteria: at most 5 yes/no rules every company must meet, each "
            "checkable from public information about the company. Write each as "
            "a statement about the company, e.g. \"Company's headquarters and "
            "main base of operations is in the United Kingdom, not just a UK "
            'office".\n'
            "- Every rule a company must pass filters some out, so write rules "
            "from the project's listed fields (sectors, locations, company "
            "sizes, funding stages, ownership, growth signals, exclusions). The "
            "description may stand in for sector, location, size or stage only "
            "when that field is empty. The description shapes the query only "
            'otherwise: never turn words like "fast-growing", "scale-up" or '
            '"likely to hire" into a rule.\n'
            "- One subject per rule. The size rule is headcount or revenue "
            "only, never growth; the funding rule is stage and recency only. "
            "The only merge allowed: when the project lists companies to "
            'exclude, add them to the sector rule as "... and is not a <excluded '
            "kind of company>\", using the project's own words. With none "
            "listed, a rule never says what a company is not.\n"
            "- When funding stages are given, the funding rule says the latest "
            f"round was announced in the last {recent_years} years. When "
            "ownership is given or implied, include whether the company is "
            "independent "
            "rather than acquired by or a subsidiary of another.\n"
            "- Growth signals, only when listed, are one rule of their own "
            "(checks: other), never folded into another rule.\n"
            "- checks: what each rule is about: hq (headquarters or location), "
            "sector, funding (stage or recency of funding), size (headcount or "
            "revenue), ownership (independence, PE, public), or other.\n"
            "- Rules describe the company only. Never write rules about job "
            "roles, hiring, vacancies or workplace models (remote, hybrid): "
            "those are checked later, role by role.\n"
            "- Locations are alternatives: a company in any one of them fits. "
            "The headquarters rule accepts all of them at their broadest: when "
            "a country is listed it names the country only, and never narrows "
            'to a city ("in the United Kingdom", not "in London, United '
            'Kingdom"). Cities and regions may appear in the query.\n'
            "- Do not add rules the project does not ask for."
        ),
        HumanMessage(
            f"Project criteria:\n{format_criteria(company_criteria(criteria))}"
        ),
    ]


def format_exa_candidate(candidate: dict[str, Any]) -> str:
    lines = [f"Domain: {candidate['domain']}", f"Name: {candidate['name']}"]
    if candidate["description"]:
        lines.append(f"Description: {candidate['description']}")
    lines.append("Exa's checks against its own company profile (not verified):")
    lines += [
        f"- {v['criterion']}: {v['satisfied']}. {v['reasoning']}"
        for v in candidate["verdicts"]
    ]
    lines.append("Facts, each with its sources:")
    lines += [
        f"- {key}: {iso_text(found['value'])} (sources: {', '.join(found['refs'])})"
        for key, found in candidate["facts"].items()
    ]
    if candidate["flags"]:
        lines.append("Needs review (Exa contradicts itself here):")
        lines += [f"- {f['detail']}" for f in candidate["flags"]]
    lines.append("Evidence URLs:")
    lines += [f"- {url}" for url in sorted(evidence_urls(candidate))]
    return "\n".join(lines)


def iso_text(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def evidence_urls(candidate: dict[str, Any]) -> set[str]:
    # The only URLs a fit reason may link.
    urls = {e["source_url"] for e in candidate["evidence"]}
    urls |= {u for found in candidate["facts"].values() for u in found["refs"]}
    return urls


def score_fit(
    criteria: dict[str, Any], candidates: list[dict[str, Any]]
) -> list[BaseMessage]:
    blocks = "\n\n".join(format_exa_candidate(c) for c in candidates)
    return [
        SystemMessage(
            f"{CONTEXT}\n\nScore how well each company fits the project, from 0 "
            "(clearly not a fit) to 100 (an ideal target). Judge sector, location, "
            "size, stage and signs of growth or senior hiring against the criteria. "
            "Exa's checks come from its own company profile and can be wrong; "
            "trust facts with outside sources more, and score lower when the "
            "company needs review on a point the project cares about. "
            "Weigh estimated revenue, ownership and growth signals only where the "
            "evidence states them; never assume them. Give 1 to 3 short reasons "
            "per company; each reason's evidence_url must be one of that "
            "company's evidence URLs, or null if none supports it. Return one "
            "score per company, keyed by its domain exactly as given."
        ),
        HumanMessage(
            f"Project criteria:\n{format_criteria(criteria)}\n\nCompanies:\n\n{blocks}"
        ),
    ]
