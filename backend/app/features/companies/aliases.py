"""Brand and subsidiary domains a consultant adds to a company.

An alias makes find_company_by_domain resolve that domain to the company, so
discovery, manual adds and uploads all land on one record.
"""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.companies import queries
from app.features.companies.routes import load_company
from app.features.companies.schemas import AliasIn, AliasOut

logger = logging.getLogger(__name__)

router = APIRouter(tags=["companies"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


@router.post("/companies/{company_id}/aliases", status_code=status.HTTP_201_CREATED)
async def add(
    company_id: UUID, body: AliasIn, user: User, conn: Conn
) -> list[AliasOut]:
    # Companies are org-wide, so any member of the org may add an alias.
    company = await load_company(conn, user, company_id)
    domain = body.alias_domain
    if domain == company["domain"]:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That is the company's own domain"
        )
    owner = await queries.find_company_by_domain(conn, user.org_id, domain)
    if owner is not None:
        # Merging two company records is not supported, so this is refused.
        detail = (
            f"{domain} is already an alias of this company"
            if owner["id"] == company_id
            else f"{domain} already belongs to {owner['name']}"
        )
        raise HTTPException(status.HTTP_409_CONFLICT, detail)
    if not await queries.add_alias(conn, user.org_id, company_id, domain, body.kind):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{domain} is already an alias")
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "company",
        company_id,
        "add_alias",
        after={"alias_domain": domain, "kind": body.kind},
    )
    logger.info("Added alias to company %s", company_id)
    rows = await queries.list_aliases(conn, user.org_id, company_id)
    return [AliasOut(**row) for row in rows]


@router.delete(
    "/companies/{company_id}/aliases/{alias_domain}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove(
    company_id: UUID, alias_domain: str, user: User, conn: Conn
) -> Response:
    await load_company(conn, user, company_id)
    row = await queries.delete_alias(conn, user.org_id, company_id, alias_domain)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alias not found")
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "company",
        company_id,
        "remove_alias",
        before=row,
    )
    logger.info("Removed alias from company %s", company_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
