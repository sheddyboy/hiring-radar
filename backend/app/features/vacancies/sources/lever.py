"""Lever public postings API. Boards live on the global or the EU host, so a
404 on the global host is retried on the EU one. Raises on a failed fetch."""

from typing import Any

import httpx
from pydantic import BaseModel

from app.features.vacancies.sources.common import (
    check_board,
    from_epoch_ms,
    job,
    text_extract,
    workplace_model,
)
from app.integrations.http import request
from app.tracing import set_result_count, tool_span

SOURCE = "lever"
HOSTS = ("https://api.lever.co", "https://api.eu.lever.co")


class Categories(BaseModel):
    location: str | None = None
    commitment: str | None = None


class LeverPosting(BaseModel):
    id: str
    text: str
    hostedUrl: str
    categories: Categories = Categories()
    workplaceType: str | None = None
    createdAt: int | None = None
    descriptionPlain: str | None = None


def to_job(raw: LeverPosting) -> dict[str, Any]:
    return job(
        source=SOURCE,
        source_job_id=raw.id,
        url=raw.hostedUrl,
        title=raw.text,
        location=raw.categories.location,
        workplace_model=workplace_model(raw.workplaceType),
        employment_type=raw.categories.commitment,
        posted_at=from_epoch_ms(raw.createdAt),
        description_extract=text_extract(raw.descriptionPlain),
    )


async def get_postings(board: str) -> list[Any]:
    for host in HOSTS:
        try:
            response = await request(
                "GET", f"{host}/v0/postings/{board}", params={"mode": "json"}
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404 and host != HOSTS[-1]:
                continue
            raise
        return response.json()
    raise AssertionError("unreachable")


async def fetch_jobs(board: str) -> list[dict[str, Any]]:
    with tool_span("ats.lever", board) as span:
        postings = await get_postings(check_board(board))
        jobs = [to_job(LeverPosting.model_validate(raw)) for raw in postings]
        set_result_count(span, len(jobs))
    return jobs
