import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.config import get_settings
from app.db import get_conn
from app.features.companies import queries as company_queries
from app.features.projects.routes import load_editable, load_project
from app.features.signals import queries as signal_queries
from app.features.vacancies import queries
from app.features.vacancies.corrections import apply_corrections
from app.features.vacancies.schemas import (
    CompanyVacancyOut,
    ProjectVacancyOut,
    ProjectVacancyUpdate,
    ReviewStatus,
    SourceFilter,
    Status,
    StatusFilter,
    VacancySummaryOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["vacancies"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


@router.get("/companies/{company_id}/vacancies")
async def list_for_company(
    company_id: UUID,
    user: User,
    conn: Conn,
    status_filter: Annotated[Status | None, Query(alias="status")] = None,
    project_id: UUID | None = None,
) -> list[CompanyVacancyOut]:
    # Every role stored for the company, newest first. Refreshes fill this.
    # With project_id, each role also carries its score for that project.
    company = await company_queries.get_company(conn, user.org_id, company_id)
    if company is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Company not found")
    if project_id is None:
        rows = await queries.list_company_vacancies(
            conn, user.org_id, company_id, status_filter
        )
        return [CompanyVacancyOut(**apply_corrections(row)) for row in rows]
    await load_project(conn, user, project_id)
    rows = await queries.list_company_vacancies_for_project(
        conn, user.org_id, company_id, project_id, status_filter
    )
    min_score = get_settings().vacancy_min_relevance_score
    return [
        CompanyVacancyOut(
            **apply_corrections(row),
            # The project list hides duplicates whatever their score.
            shown_in_project=row["relevance_score"] is not None
            and row["relevance_score"] >= min_score
            and row["duplicate_of"] is None,
        )
        for row in rows
    ]


@router.get("/projects/{project_id}/vacancies/summary")
async def summary_for_project(
    project_id: UUID, user: User, conn: Conn
) -> VacancySummaryOut:
    # What the project list shows and hides, so an empty list explains itself.
    await load_project(conn, user, project_id)
    min_score = get_settings().vacancy_min_relevance_score
    counts = await queries.count_project_vacancies(
        conn, user.org_id, project_id, min_score
    )
    candidates = await queries.list_scoring_candidates(conn, user.org_id, project_id)
    awaiting = sum(1 for row in candidates if row["scored_at"] is None)
    return VacancySummaryOut(**counts, awaiting_score=awaiting, min_score=min_score)


@router.get("/projects/{project_id}/vacancies")
async def list_for_project(
    project_id: UUID,
    user: User,
    conn: Conn,
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
    status_filter: Annotated[StatusFilter | None, Query(alias="status")] = "open",
    review_status: Annotated[ReviewStatus | None, Query()] = None,
    source: Annotated[SourceFilter, Query()] = "all",
) -> list[ProjectVacancyOut]:
    # Scored roles, best first. Low scores are hidden unless min_score asks.
    await load_project(conn, user, project_id)
    if min_score is None:
        min_score = get_settings().vacancy_min_relevance_score
    rows = await queries.list_project_vacancies(
        conn, user.org_id, project_id, min_score, status_filter, review_status, source
    )
    signals = await signal_queries.recent_signals(
        conn, user.org_id, [row["company_id"] for row in rows]
    )
    return [
        ProjectVacancyOut(
            **apply_corrections(row), signals=signals.get(row["company_id"], [])
        )
        for row in rows
    ]


async def load_project_vacancy(
    conn: AsyncConnection, user: CurrentUser, project_id: UUID, vacancy_id: UUID
) -> dict:
    row = await queries.get_project_vacancy(conn, user.org_id, project_id, vacancy_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vacancy not in project")
    return row


@router.patch("/projects/{project_id}/vacancies/{vacancy_id}")
async def update(
    project_id: UUID,
    vacancy_id: UUID,
    body: ProjectVacancyUpdate,
    user: User,
    conn: Conn,
) -> ProjectVacancyOut:
    await load_editable(conn, user, project_id)
    before = await load_project_vacancy(conn, user, project_id, vacancy_id)
    changes = {
        key: value
        for key, value in body.model_dump(exclude_none=True).items()
        if before[key] != value
    }
    if not changes:
        return ProjectVacancyOut(**apply_corrections(before))
    await queries.update_project_vacancy(
        conn, user.org_id, project_id, vacancy_id, changes
    )
    old = {key: before[key] for key in changes}
    context = {
        "project_id": project_id,
        "vacancy_title": apply_corrections(before)["title"],
    }
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "project_vacancy",
        vacancy_id,
        "update",
        before={**context, **old},
        after={**context, **changes},
    )
    await queries.add_vacancy_events(
        conn,
        user.org_id,
        [
            {
                "vacancy_id": vacancy_id,
                "kind": "edited",
                "actor_id": user.user_id,
                "data": {"project_id": project_id, "before": old, "after": changes},
            }
        ],
    )
    logger.info("Updated vacancy %s in project %s", vacancy_id, project_id)
    after = await load_project_vacancy(conn, user, project_id, vacancy_id)
    return ProjectVacancyOut(**apply_corrections(after))
