"""Ashby public job board API. Unlisted jobs are skipped. Raises on a failed
fetch, never returns [] for one."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.features.vacancies.sources.common import (
    check_board,
    job,
    text_extract,
    workplace_model,
)
from app.integrations.http import request
from app.tracing import set_result_count, tool_span

SOURCE = "ashby"
BASE_URL = "https://api.ashbyhq.com/posting-api/job-board"
# The hosted board page, which names the organisation and its website.
BOARD_PAGE_URL = "https://jobs.ashbyhq.com"
EMPLOYMENT_TYPES = {
    "FullTime": "Full-time",
    "PartTime": "Part-time",
    "Intern": "Internship",
    "Contract": "Contract",
    "Temporary": "Temporary",
}


class AshbyJob(BaseModel):
    id: str
    title: str
    jobUrl: str
    location: str | None = None
    employmentType: str | None = None
    workplaceType: str | None = None
    isRemote: bool | None = None
    isListed: bool = True
    publishedAt: datetime | None = None
    descriptionPlain: str | None = None


class BoardResponse(BaseModel):
    jobs: list[AshbyJob]


def to_job(raw: AshbyJob) -> dict[str, Any]:
    model = workplace_model(raw.workplaceType) or ("remote" if raw.isRemote else None)
    return job(
        source=SOURCE,
        source_job_id=raw.id,
        url=raw.jobUrl,
        title=raw.title,
        location=raw.location,
        workplace_model=model,
        employment_type=EMPLOYMENT_TYPES.get(raw.employmentType or "")
        or raw.employmentType,
        posted_at=raw.publishedAt,
        description_extract=text_extract(raw.descriptionPlain),
    )


async def fetch_jobs(board: str) -> list[dict[str, Any]]:
    with tool_span("ats.ashby", board) as span:
        response = await request("GET", f"{BASE_URL}/{check_board(board)}")
        board_jobs = BoardResponse.model_validate(response.json()).jobs
        jobs = [to_job(raw) for raw in board_jobs if raw.isListed]
        set_result_count(span, len(jobs))
    return jobs
