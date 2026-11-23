"""Roles a consultant adds by hand to a project.

A manual role is possibly_live, never verified_live: only ATS feeds and careers
pages confirm a role is live. The consultant scores it, so it costs no LLM call,
and refresh never closes it because no feed lists it.
"""

import logging
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.companies.routes import load_project_company
from app.features.projects.routes import load_editable
from app.features.vacancies import queries
from app.features.vacancies.corrections import apply_corrections
from app.features.vacancies.matching import seniority
from app.features.vacancies.routes import load_project_vacancy
from app.features.vacancies.schemas import ManualVacancyIn, ProjectVacancyOut

logger = logging.getLogger(__name__)

router = APIRouter(tags=["vacancies"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


@router.post("/projects/{project_id}/vacancies", status_code=status.HTTP_201_CREATED)
async def add(
    project_id: UUID, body: ManualVacancyIn, user: User, conn: Conn
) -> ProjectVacancyOut:
    await load_editable(conn, user, project_id)
    company = await load_project_company(conn, user, project_id, body.company_id)
    existing = await queries.find_vacancy_by_url(
        conn, user.org_id, body.company_id, body.url
    )
    if existing is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{company['name']} already has a role with that link: {existing['title']}",
        )
    fields = body.model_dump(
        include={"title", "url", "location", "workplace_model", "employment_type"}
    )
    vacancy_id = await queries.insert_vacancy(
        conn,
        user.org_id,
        {
            **fields,
            "company_id": body.company_id,
            "closes_at": body.closes_at,
            "source": queries.MANUAL,
            "source_job_id": str(uuid4()),
            "seniority": seniority(body.title),
            "status": "possibly_live",
        },
    )
    reason = body.note or f"Added by hand by {user.full_name}"
    await queries.upsert_project_vacancies(
        conn,
        user.org_id,
        project_id,
        [
            {
                "vacancy_id": vacancy_id,
                "relevance_score": body.relevance_score,
                "score_reasons": [{"reason": reason, "evidence_url": body.url}],
            }
        ],
    )
    await queries.add_vacancy_events(
        conn,
        user.org_id,
        [
            {
                "vacancy_id": vacancy_id,
                "kind": "first_seen",
                "actor_id": user.user_id,
                "data": {"source": queries.MANUAL, "project_id": project_id},
            }
        ],
    )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "vacancy",
        vacancy_id,
        "create",
        after={
            "project_id": project_id,
            "company_id": body.company_id,
            "relevance_score": body.relevance_score,
            **fields,
        },
    )
    logger.info("Added manual vacancy %s to project %s", vacancy_id, project_id)
    row = await load_project_vacancy(conn, user, project_id, vacancy_id)
    return ProjectVacancyOut(**apply_corrections(row))
