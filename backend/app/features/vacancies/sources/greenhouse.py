"""Greenhouse public job board API. Raises on a failed fetch, never returns []
for one, so a refresh can't mistake an outage for every role closing."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.features.vacancies.sources.common import check_board, html_to_extract, job
from app.integrations.http import request
from app.tracing import set_result_count, tool_span

SOURCE = "greenhouse"
BASE_URL = "https://boards-api.greenhouse.io/v1/boards"


class Location(BaseModel):
    name: str | None = None


class GreenhouseJob(BaseModel):
    id: int
    title: str
    absolute_url: str
    location: Location | None = None
    first_published: datetime | None = None
    updated_at: datetime | None = None
    content: str | None = None


class JobsResponse(BaseModel):
    jobs: list[GreenhouseJob]


def to_job(raw: GreenhouseJob) -> dict[str, Any]:
    return job(
        source=SOURCE,
        source_job_id=str(raw.id),
        url=raw.absolute_url,
        title=raw.title,
        location=raw.location.name if raw.location else None,
        posted_at=raw.first_published or raw.updated_at,
        description_extract=html_to_extract(raw.content),
    )


async def fetch_jobs(board: str) -> list[dict[str, Any]]:
    with tool_span("ats.greenhouse", board) as span:
        response = await request(
            "GET",
            f"{BASE_URL}/{check_board(board)}/jobs",
            params={"content": "true"},
        )
        jobs = [
            to_job(raw) for raw in JobsResponse.model_validate(response.json()).jobs
        ]
        set_result_count(span, len(jobs))
    return jobs
