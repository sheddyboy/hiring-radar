from uuid import UUID

from pydantic import BaseModel

from app.features.companies.discovery.shapes import PlannedCriterion


class PreviewCompanyOut(BaseModel):
    name: str | None
    domain: str | None
    url: str | None
    # Exa's description, cut to 200 characters.
    description: str | None
    location: str | None


class DiscoveryPreviewOut(BaseModel):
    # Start discovery with {"preview_id": ...} to send Exa exactly this plan.
    preview_id: UUID
    # What a run would send Exa: our query and our criteria with their tags.
    query: str
    criteria: list[PlannedCriterion]
    # True when the LLM reply was unusable and the description became the query.
    plan_fallback: bool
    # Rules the LLM wrote that no project field asked for (e.g. growth from the
    # description), left out of the plan.
    rules_dropped: int
    # How Exa read the query by itself. Preview takes no criteria, so these
    # and the samples say nothing about whether ours are too strict.
    exa_criteria: list[str]
    samples: list[PreviewCompanyOut]
    cost_dollars: float
    cost_source: str
