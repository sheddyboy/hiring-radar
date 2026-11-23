"""The org's default schedule: what projects run on unless they set their own.
Everyone in the org reads it; admins change it."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.config import get_settings
from app.db import get_conn
from app.features.schedules import queries
from app.features.schedules.queries import SETTINGS
from app.features.schedules.schemas import OrgScheduleIn, OrgScheduleOut

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/settings/schedule", tags=["settings"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]


def to_out(row: dict) -> OrgScheduleOut:
    return OrgScheduleOut(**row, schedules_enabled=get_settings().schedules_enabled)


@router.get("")
async def get_schedule(user: User, conn: Conn) -> OrgScheduleOut:
    return to_out(await queries.get_org_settings(conn, user.org_id))


@router.put("")
async def put_schedule(body: OrgScheduleIn, user: User, conn: Conn) -> OrgScheduleOut:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can change this")
    before = await queries.get_org_settings(conn, user.org_id)
    values = body.model_dump()
    await queries.upsert_org_settings(conn, user.org_id, user.user_id, values)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "org_settings",
        user.org_id,
        "update",
        before={key: before[key] for key in SETTINGS},
        after=values,
    )
    logger.info("Org schedule updated")
    return to_out(await queries.get_org_settings(conn, user.org_id))
