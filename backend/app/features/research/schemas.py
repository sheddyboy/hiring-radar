from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.features.research.shapes import ResearchNotes, Source


class ResearchOut(BaseModel):
    # Notes from Exa's agent after our source checks; not checked facts.
    id: UUID
    company_id: UUID
    project_id: UUID | None
    run_id: UUID | None
    effort: str
    summary: str
    notes: ResearchNotes
    sources: list[Source]
    cost_dollars: float
    cost_source: str
    created_at: datetime
