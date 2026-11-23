import logging
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.companies import queries
from app.features.companies.schemas import (
    CompanyAtsUpdate,
    CompanyDetail,
    CompanyIn,
    CompanyOut,
    CompanyRefreshUpdate,
    ProjectCompanyOut,
    ProjectCompanyUpdate,
    Status,
)
from app.features.exclusions import queries as exclusion_queries
from app.features.projects.routes import load_editable, load_project
from app.features.schedules import queries as schedule_queries
from app.features.schedules.rules import company_schedule_for

logger = logging.getLogger(__name__)

router = APIRouter(tags=["companies"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


async def load_project_company(
    conn: AsyncConnection, user: CurrentUser, project_id: UUID, company_id: UUID
) -> dict:
    row = await queries.get_project_company(conn, user.org_id, project_id, company_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Company not in project")
    return row


@router.get("/projects/{project_id}/companies")
async def list_for_project(
    project_id: UUID,
    user: User,
    conn: Conn,
    status_filter: Annotated[Status | None, Query(alias="status")] = None,
) -> list[ProjectCompanyOut]:
    await load_project(conn, user, project_id)
    rows = await queries.list_project_companies(
        conn, user.org_id, project_id, status_filter
    )
    return [ProjectCompanyOut(**row) for row in rows]


@router.post("/projects/{project_id}/companies", status_code=status.HTTP_201_CREATED)
async def add_to_project(
    project_id: UUID, body: CompanyIn, user: User, conn: Conn
) -> ProjectCompanyOut:
    # A consultant adds a company by hand; it joins the project as 'new'.
    await load_editable(conn, user, project_id)
    existing = await queries.find_company_by_domain(conn, user.org_id, body.domain)
    # An alias hit is checked against the company's main domain too.
    domains = {body.domain, existing["domain"]} if existing else {body.domain}
    for domain in domains:
        if await exclusion_queries.is_excluded(conn, user.org_id, domain, body.name):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Company is on the exclusion list",
            )
    if existing and await queries.get_project_company(
        conn, user.org_id, project_id, existing["id"]
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "Company already in project")
    values = body.model_dump(exclude_none=True)
    company, _ = await queries.upsert_company(conn, user.org_id, values)
    await queries.link_project_company(
        conn, user.org_id, project_id, company["id"], "user"
    )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "project_company",
        company["id"],
        "add",
        after={"project_id": project_id, **values},
    )
    logger.info("Added company %s to project %s", company["id"], project_id)
    return ProjectCompanyOut(
        **await load_project_company(conn, user, project_id, company["id"])
    )


@router.patch("/projects/{project_id}/companies/{company_id}")
async def set_status(
    project_id: UUID,
    company_id: UUID,
    body: ProjectCompanyUpdate,
    user: User,
    conn: Conn,
) -> ProjectCompanyOut:
    await load_editable(conn, user, project_id)
    before = await load_project_company(conn, user, project_id, company_id)
    if before["status"] == body.status:
        return ProjectCompanyOut(**before)
    await queries.update_project_company_status(
        conn, user.org_id, project_id, company_id, body.status, user.user_id
    )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "project_company",
        company_id,
        "update_status",
        before={"project_id": project_id, "status": before["status"]},
        after={"project_id": project_id, "status": body.status},
    )
    return ProjectCompanyOut(
        **await load_project_company(conn, user, project_id, company_id)
    )


async def load_company(
    conn: AsyncConnection, user: CurrentUser, company_id: UUID
) -> dict:
    company = await queries.get_company(conn, user.org_id, company_id)
    if company is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Company not found")
    return company


async def refresh_schedule(conn: AsyncConnection, user: CurrentUser, company_id: UUID):
    # (state, next due) by the rules the scheduler uses. A company on its own
    # schedule that no active project monitors is never queued.
    row = await schedule_queries.get_company_schedule(conn, user.org_id, company_id)
    schedule = company_schedule_for(row, datetime.now(UTC))
    if schedule["state"] != "follows_projects" and row["host_project_id"] is None:
        return "not_monitored", None
    return schedule["state"], schedule["next_due_at"]


@router.get("/companies/{company_id}")
async def get_one(company_id: UUID, user: User, conn: Conn) -> CompanyDetail:
    company = await load_company(conn, user, company_id)
    aliases = await queries.list_aliases(conn, user.org_id, company_id)
    found = await queries.list_evidence(conn, user.org_id, company_id)
    state, next_at = await refresh_schedule(conn, user, company_id)
    return CompanyDetail(
        **company,
        aliases=aliases,
        evidence=found,
        refresh_state=state,
        next_refresh_at=next_at,
    )


@router.patch("/companies/{company_id}/refresh-schedule")
async def set_refresh_schedule(
    company_id: UUID, body: CompanyRefreshUpdate, user: User, conn: Conn
) -> CompanyOut:
    # Any member of the org, like the ATS board: companies are org-wide.
    company = await load_company(conn, user, company_id)
    before = {"refresh_frequency": company["refresh_frequency"]}
    after = body.model_dump()
    if before == after:
        return CompanyOut(**company)
    await queries.update_company_refresh_frequency(
        conn, user.org_id, company_id, body.refresh_frequency
    )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "company",
        company_id,
        "update_refresh_frequency",
        before=before,
        after=after,
    )
    logger.info("Set refresh schedule for company %s", company_id)
    return CompanyOut(**await load_company(conn, user, company_id))


@router.patch("/companies/{company_id}")
async def set_ats(
    company_id: UUID, body: CompanyAtsUpdate, user: User, conn: Conn
) -> CompanyOut:
    # Companies are org-wide, so any member of the org may set the board.
    company = await load_company(conn, user, company_id)
    before = {key: company[key] for key in ("ats_provider", "ats_board")}
    after = body.model_dump()
    if before == after:
        return CompanyOut(**company)
    await queries.update_company_ats(
        conn, user.org_id, company_id, body.ats_provider, body.ats_board
    )
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "company",
        company_id,
        "update_ats",
        before=before,
        after=after,
    )
    logger.info("Set ATS for company %s", company_id)
    return CompanyOut(**await load_company(conn, user, company_id))
