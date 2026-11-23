"""Workable public widget API. It lists a job once per location, so entries are
grouped by shortcode, the job's ID. It says only whether a job is remote, not
hybrid or onsite. Raises on a failed fetch, never returns [] for one."""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel

from app.features.vacancies.sources.common import check_board, html_to_extract, job
from app.integrations.http import request
from app.tracing import set_result_count, tool_span

SOURCE = "workable"
WIDGET_URL = "https://apply.workable.com/api/v1/widget/accounts"
# The account's own details, including the company website it gives.
ACCOUNT_URL = "https://apply.workable.com/api/v1/accounts"


class Place(BaseModel):
    city: str | None = None
    country: str | None = None
    hidden: bool = False


class WorkableJob(BaseModel):
    shortcode: str
    title: str
    url: str
    city: str | None = None
    country: str | None = None
    locations: list[Place] = []
    telecommuting: bool = False
    employment_type: str | None = None
    published_on: date | None = None
    description: str | None = None


class WidgetResponse(BaseModel):
    jobs: list[WorkableJob]


def places(raw: WorkableJob) -> list[str]:
    # "London, United Kingdom" for each place the entry shows.
    shown = [p for p in raw.locations if not p.hidden] or [
        Place(city=raw.city, country=raw.country)
    ]
    labels = [", ".join(part for part in (p.city, p.country) if part) for p in shown]
    return [label for label in labels if label]


def to_job(entries: list[WorkableJob]) -> dict[str, Any]:
    # One job from every entry sharing its shortcode, each place once.
    first = entries[0]
    found = dict.fromkeys(label for raw in entries for label in places(raw))
    posted = first.published_on
    return job(
        source=SOURCE,
        source_job_id=first.shortcode,
        url=first.url,
        title=first.title,
        location="; ".join(found) or None,
        workplace_model="remote" if first.telecommuting else None,
        employment_type=first.employment_type or None,
        posted_at=datetime(posted.year, posted.month, posted.day) if posted else None,
        description_extract=html_to_extract(first.description),
    )


async def get_jobs(board: str) -> list[WorkableJob]:
    response = await request(
        "GET", f"{WIDGET_URL}/{check_board(board)}", params={"details": "true"}
    )
    return WidgetResponse.model_validate(response.json()).jobs


async def get_account(board: str) -> dict[str, Any]:
    # {"name": ..., "url": the company website, ...}; raises like a fetch.
    response = await request("GET", f"{ACCOUNT_URL}/{check_board(board)}")
    account = response.json()
    if not isinstance(account, dict):
        raise ValueError("Workable account is not an object")
    return account


async def fetch_jobs(board: str) -> list[dict[str, Any]]:
    with tool_span("ats.workable", board) as span:
        grouped: dict[str, list[WorkableJob]] = {}
        for raw in await get_jobs(board):
            grouped.setdefault(raw.shortcode, []).append(raw)
        jobs = [to_job(entries) for entries in grouped.values()]
        set_result_count(span, len(jobs))
    return jobs
