"""Prompt builder for vacancy relevance scoring."""

from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel

from app.features.projects.criteria import format_criteria

CONTEXT = (
    "You help a UK executive search firm spot open roles it "
    "could win a search assignment for. Each role below is live on the hiring "
    "company's own jobs board, unless it says it was found by web search."
)


# LLM output shapes. OpenAI strict structured outputs need every field required.
class DimensionScore(BaseModel):
    score: int
    reason: str


class RoleScore(BaseModel):
    # Field names match DIMENSIONS in schemas.py, so scoring reads them by name.
    role: str
    score: int
    reasons: list[str]
    sector: DimensionScore
    role_fit: DimensionScore
    location: DimensionScore
    seniority: DimensionScore
    commercial: DimensionScore
    agency_demand: DimensionScore


class RoleScoreList(BaseModel):
    scores: list[RoleScore]


def format_role(key: str, vacancy: dict[str, Any]) -> str:
    lines = [f"[{key}] {vacancy['title']} at {vacancy['company_name']}"]
    if vacancy.get("source") == "search":
        lines.append(
            "found by web search, not confirmed live on the company's own site"
        )
    for field in ("location", "workplace_model", "employment_type", "seniority"):
        if vacancy.get(field):
            lines.append(f"{field}: {vacancy[field]}")
    if vacancy.get("description_extract"):
        lines.append(f"extract: {vacancy['description_extract']}")
    for signal in vacancy.get("signals", []):
        lines.append(
            f"company news ({signal['kind']}, {signal['published_at']:%Y-%m-%d}): "
            f"{signal['summary']}"
        )
    return "\n".join(lines)


def score_relevance(
    criteria: dict[str, Any], batch: list[tuple[str, dict[str, Any]]]
) -> list[BaseMessage]:
    blocks = "\n\n".join(format_role(key, vacancy) for key, vacancy in batch)
    return [
        SystemMessage(
            f"{CONTEXT}\n\nScore how relevant each role is to the project, from 0 "
            "(no use to the firm here) to 100 (exactly the kind of senior hire the "
            "project targets). Judge the function against the target roles, the "
            "seniority, and the location against the project's locations; remote "
            "roles open to those locations count. Score low when the role is "
            "junior, outside the target functions or clearly in another country. "
            "Give 1 to 3 short reasons per role for the overall score.\n\n"
            "Also score each role from 0 to 100 on six parts, each with one "
            "short reason:\n"
            "- sector: the company and role against the project's sectors and "
            "description.\n"
            "- role_fit: the role's function against the project's target roles "
            "and description: high for a target role, middling for a close "
            "neighbour (e.g. Chief of Staff against COO), low for another "
            "function.\n"
            "- location: the role's location and workplace model against the "
            "project's locations; remote roles open to them count.\n"
            "- seniority: the role's level against the project's seniority "
            "levels, whatever its function.\n"
            "- commercial: how valuable a search assignment this would be for "
            "the firm: senior, hard to fill, central to the business.\n"
            "- agency_demand: how likely the company is to use an external search "
            "firm for it: senior or specialist roles, signs it is hard to fill. "
            "Score low for junior or volume hiring, or when the advert says no "
            "agencies. Recent company news counts too: new funding, expansion, "
            "a leadership change or restructuring raise the odds it hires "
            "senior people through a search firm.\n"
            "The overall score is your own judgement, not an average: a role in "
            "the wrong country or far too junior scores low overall even if other "
            "parts are high. When the overall is well below most parts, the first "
            "reason must say which part or fact holds it down.\n\n"
            "Base every reason only on the role details and company news given. "
            "Return one score per role, keyed by its id exactly as given, e.g. R1."
        ),
        HumanMessage(
            f"Project criteria:\n{format_criteria(criteria)}\n\nRoles:\n\n{blocks}"
        ),
    ]
