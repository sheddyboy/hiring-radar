import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.templates import queries
from app.features.templates.schemas import TemplateCreate, TemplateOut, TemplateUpdate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/templates", tags=["templates"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

NAME_TAKEN = "A template with this name already exists"


async def load_template(conn: AsyncConnection, user: CurrentUser, tid: UUID) -> dict:
    template = await queries.get_template(conn, user.org_id, tid)
    if template is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    return template


async def load_editable(conn: AsyncConnection, user: CurrentUser, tid: UUID) -> dict:
    # Anyone in the org may use a template; only its creator or an admin
    # may change it.
    template = await load_template(conn, user, tid)
    if user.role != "admin" and template["created_by"] != user.user_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only its creator or an admin can change it"
        )
    return template


@router.get("")
async def list_all(user: User, conn: Conn) -> list[TemplateOut]:
    rows = await queries.list_templates(conn, user.org_id)
    return [TemplateOut(**row) for row in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(body: TemplateCreate, user: User, conn: Conn) -> TemplateOut:
    values = body.model_dump(mode="json")
    tid = await queries.create_template(conn, user.org_id, user.user_id, values)
    if tid is None:
        raise HTTPException(status.HTTP_409_CONFLICT, NAME_TAKEN)
    await write_audit(
        conn, user.org_id, user.user_id, "template", tid, "create", after=values
    )
    logger.info("Created template %s", tid)
    return TemplateOut(**await load_template(conn, user, tid))


@router.patch("/{template_id}")
async def edit(
    template_id: UUID, body: TemplateUpdate, user: User, conn: Conn
) -> TemplateOut:
    template = await load_editable(conn, user, template_id)
    # Criteria is replaced whole, with defaults filled in.
    changes = body.model_dump(mode="json", exclude_none=True)
    if not changes:
        return TemplateOut(**template)
    if "name" in changes and await queries.name_taken(
        conn, user.org_id, changes["name"], template_id
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, NAME_TAKEN)
    await queries.update_template(conn, user.org_id, template_id, changes)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "template",
        template_id,
        "update",
        # The current name always goes in before, so history can name it.
        before={"name": template["name"]} | {key: template[key] for key in changes},
        after=changes,
    )
    logger.info("Updated template %s", template_id)
    return TemplateOut(**await load_template(conn, user, template_id))


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(template_id: UUID, user: User, conn: Conn) -> Response:
    template = await load_editable(conn, user, template_id)
    await queries.delete_template(conn, user.org_id, template_id)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "template",
        template_id,
        "delete",
        before={"name": template["name"], "criteria": template["criteria"]},
    )
    logger.info("Deleted template %s", template_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
