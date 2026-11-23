"""Read hiring signals for a company or a project. The 'signals' run writes them."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.auth import CurrentUser, get_current_user
from app.config import get_settings
from app.db import get_conn
from app.features.companies.routes import load_company
from app.features.projects.routes import load_project
from app.features.signals import queries
from app.features.signals.schemas import ProjectSignalOut, SignalOut
from app.features.signals.shapes import SignalKind

router = APIRouter(tags=["signals"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]
# The project feed's periods, in days.
PERIODS = (30, 90, 365)
MAX_PROJECT_SIGNALS = 500


@router.get("/companies/{company_id}/signals")
async def company_signals(company_id: UUID, user: User, conn: Conn) -> list[SignalOut]:
    await load_company(conn, user, company_id)
    rows = await queries.list_company_signals(conn, user.org_id, company_id)
    return [SignalOut(**row) for row in rows]


@router.get("/projects/{project_id}/signals")
async def project_signals(
    project_id: UUID,
    user: User,
    conn: Conn,
    days: int = 90,
    kind: SignalKind | None = None,
    without_roles: bool = False,
) -> list[ProjectSignalOut]:
    # News at the project's companies, newest first; without_roles keeps only
    # companies with no relevant role open: the pre-vacancy leads.
    if days not in PERIODS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "days must be 30, 90 or 365"
        )
    await load_project(conn, user, project_id)
    rows = await queries.list_project_signals(
        conn,
        user.org_id,
        project_id,
        datetime.now(UTC) - timedelta(days=days),
        kind,
        without_roles,
        get_settings().vacancy_min_relevance_score,
        MAX_PROJECT_SIGNALS,
    )
    return [ProjectSignalOut(**row) for row in rows]
