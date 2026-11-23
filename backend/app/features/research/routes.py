"""Read a company's research notes. The 'research' run writes them."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncConnection

from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.companies.routes import load_company
from app.features.research import queries
from app.features.research.schemas import ResearchOut

router = APIRouter(tags=["research"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


@router.get("/companies/{company_id}/research")
async def company_research(
    company_id: UUID, user: User, conn: Conn
) -> list[ResearchOut]:
    # Companies are org-wide, so any member of the org may read their notes.
    await load_company(conn, user, company_id)
    rows = await queries.list_company_research(conn, user.org_id, company_id)
    return [ResearchOut(**row) for row in rows]
