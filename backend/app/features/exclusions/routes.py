import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.exclusions import queries
from app.features.exclusions.schemas import (
    BulkResult,
    Category,
    ExclusionBulkCreate,
    ExclusionCreate,
    ExclusionOut,
    Kind,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/exclusions", tags=["exclusions"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

AUDIT_FIELDS = ("kind", "value", "category", "reason")


async def audit_created(
    conn: AsyncConnection, user: CurrentUser, rows: list[dict], bulk: bool
) -> None:
    for row in rows:
        after = {key: row[key] for key in AUDIT_FIELDS}
        if bulk:
            after["bulk"] = True
        await write_audit(
            conn,
            user.org_id,
            user.user_id,
            "exclusion",
            row["id"],
            "create",
            after=after,
        )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(body: ExclusionCreate, user: User, conn: Conn) -> ExclusionOut:
    rows = await queries.create_exclusions(
        conn, user.org_id, user.user_id, [body.model_dump()]
    )
    if not rows:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already excluded")
    await audit_created(conn, user, rows, bulk=False)
    logger.info("Created exclusion %s", rows[0]["id"])
    return ExclusionOut(**rows[0])


@router.post("/bulk", status_code=status.HTTP_201_CREATED)
async def create_bulk(body: ExclusionBulkCreate, user: User, conn: Conn) -> BulkResult:
    items = [item.model_dump() for item in body.items]
    rows = await queries.create_exclusions(conn, user.org_id, user.user_id, items)
    await audit_created(conn, user, rows, bulk=True)
    skipped = len(items) - len(rows)
    logger.info("Bulk exclusions: %d added, %d skipped", len(rows), skipped)
    return BulkResult(
        added=len(rows), skipped=skipped, items=[ExclusionOut(**r) for r in rows]
    )


@router.get("")
async def list_all(
    user: User,
    conn: Conn,
    kind: Annotated[Kind | None, Query()] = None,
    category: Annotated[Category | None, Query()] = None,
) -> list[ExclusionOut]:
    rows = await queries.list_exclusions(conn, user.org_id, kind, category)
    return [ExclusionOut(**row) for row in rows]


@router.delete("/{exclusion_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(exclusion_id: UUID, user: User, conn: Conn) -> Response:
    # Admin only: removing an exclusion can put an existing client back into discovery.
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can remove")
    row = await queries.delete_exclusion(conn, user.org_id, exclusion_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exclusion not found")
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "exclusion",
        exclusion_id,
        "delete",
        before={key: row[key] for key in AUDIT_FIELDS},
    )
    logger.info("Deleted exclusion %s", exclusion_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
