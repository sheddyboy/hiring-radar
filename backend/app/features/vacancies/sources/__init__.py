"""Job sources by ATS provider. New source = one module with
`async def fetch_jobs(board: str) -> list[dict]` and one line here."""

from collections.abc import Awaitable, Callable
from typing import Any

from app.features.vacancies.sources import (
    ashby,
    greenhouse,
    lever,
    teamtailor,
    workable,
)

FetchJobs = Callable[[str], Awaitable[list[dict[str, Any]]]]

SOURCES: dict[str, FetchJobs] = {
    "greenhouse": greenhouse.fetch_jobs,
    "lever": lever.fetch_jobs,
    "ashby": ashby.fetch_jobs,
    "teamtailor": teamtailor.fetch_jobs,
    "workable": workable.fetch_jobs,
}
