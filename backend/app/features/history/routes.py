"""Who changed what: audit_log for projects and companies, vacancy_events for
one role's timeline. Read only; every feature writes its own rows."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncConnection

from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.companies.routes import load_company
from app.features.history import queries
from app.features.history.schemas import AuditEntryOut, VacancyEventOut
from app.features.projects.routes import load_project
from app.features.vacancies.corrections import load_vacancy

router = APIRouter(tags=["history"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]
Limit = Annotated[int, Query(ge=1, le=500)]


@router.get("/projects/{project_id}/history")
async def project_history(
    project_id: UUID, user: User, conn: Conn, limit: Limit = 100
) -> list[AuditEntryOut]:
    await load_project(conn, user, project_id)
    rows = await queries.list_audit(conn, user.org_id, "project_id", project_id, limit)
    return [AuditEntryOut(**row) for row in rows]


@router.get("/companies/{company_id}/history")
async def company_history(
    company_id: UUID, user: User, conn: Conn, limit: Limit = 100
) -> list[AuditEntryOut]:
    await load_company(conn, user, company_id)
    rows = await queries.list_audit(conn, user.org_id, "company_id", company_id, limit)
    return [AuditEntryOut(**row) for row in rows]


@router.get("/vacancies/{vacancy_id}/events")
async def vacancy_events(
    vacancy_id: UUID, user: User, conn: Conn
) -> list[VacancyEventOut]:
    await load_vacancy(conn, user, vacancy_id)
    rows = await queries.list_vacancy_events(conn, user.org_id, vacancy_id)
    return [VacancyEventOut(**row) for row in rows]
