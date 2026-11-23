import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.accounts.queries import get_profile
from app.features.projects import queries
from app.features.projects.schemas import (
    MemberAdd,
    ProjectCreate,
    ProjectCriteria,
    ProjectOut,
    ProjectUpdate,
    Status,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects", tags=["projects"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

COPY_FIELDS = (
    "criteria",
    "target_volume",
    "search_frequency",
    "refresh_frequency",
    "run_time",
)


def can_edit(user: CurrentUser, members: list[dict]) -> bool:
    return user.role == "admin" or any(m["profile_id"] == user.user_id for m in members)


async def load_project(
    conn: AsyncConnection, user: CurrentUser, project_id: UUID
) -> tuple[dict, list[dict]]:
    project = await queries.get_project(conn, user.org_id, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    members = await queries.list_members(conn, user.org_id, project_id)
    return project, members


async def load_editable(
    conn: AsyncConnection, user: CurrentUser, project_id: UUID
) -> tuple[dict, list[dict]]:
    project, members = await load_project(conn, user, project_id)
    if not can_edit(user, members):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not a project member")
    return project, members


def filled(criteria: dict) -> dict:
    return ProjectCriteria.model_validate(criteria).model_dump(mode="json")


def to_out(project: dict, members: list[dict]) -> ProjectOut:
    return ProjectOut(**project, members=members)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(body: ProjectCreate, user: User, conn: Conn) -> ProjectOut:
    values = body.model_dump(mode="json")
    project = await queries.create_project(conn, user.org_id, user.user_id, values)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "project",
        project["id"],
        "create",
        after=values,
    )
    logger.info("Created project %s", project["id"])
    members = await queries.list_members(conn, user.org_id, project["id"])
    return to_out(project, members)


@router.get("")
async def list_all(
    user: User,
    conn: Conn,
    status_filter: Annotated[Status | None, Query(alias="status")] = None,
) -> list[ProjectOut]:
    rows = await queries.list_projects(conn, user.org_id, status_filter)
    return [to_out(row, []) for row in rows]


@router.get("/{project_id}")
async def get_one(project_id: UUID, user: User, conn: Conn) -> ProjectOut:
    return to_out(*await load_project(conn, user, project_id))


@router.patch("/{project_id}")
async def edit(
    project_id: UUID, body: ProjectUpdate, user: User, conn: Conn
) -> ProjectOut:
    project, members = await load_editable(conn, user, project_id)
    changes = body.model_dump(mode="json", exclude_unset=True, exclude_none=True)
    if not changes:
        return to_out(project, members)
    # Both sides may lack fields (older rows, and exclude_unset reaches into
    # criteria), so compare them with defaults filled in.
    criteria_changed = "criteria" in changes and filled(changes["criteria"]) != filled(
        project["criteria"]
    )
    updated = await queries.update_project(
        conn, user.org_id, project_id, changes, criteria_changed
    )
    if updated is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    before = {key: project[key] for key in changes}
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "project",
        project_id,
        "update",
        before=before,
        after=changes,
    )
    return to_out(updated, members)


@router.post("/{project_id}/clone", status_code=status.HTTP_201_CREATED)
async def clone(project_id: UUID, user: User, conn: Conn) -> ProjectOut:
    source, _ = await load_project(conn, user, project_id)
    values = {key: source[key] for key in COPY_FIELDS}
    values["name"] = f"Copy of {source['name']}"
    project = await queries.create_project(conn, user.org_id, user.user_id, values)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "project",
        project["id"],
        "clone",
        after={**values, "cloned_from": project_id},
    )
    members = await queries.list_members(conn, user.org_id, project["id"])
    return to_out(project, members)


@router.post("/{project_id}/members", status_code=status.HTTP_201_CREATED)
async def add_member(
    project_id: UUID, body: MemberAdd, user: User, conn: Conn
) -> ProjectOut:
    project, members = await load_editable(conn, user, project_id)
    profile = await get_profile(conn, body.profile_id)
    if profile is None or profile["org_id"] != user.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not found")
    if any(m["profile_id"] == body.profile_id for m in members):
        raise HTTPException(status.HTTP_409_CONFLICT, "Already a member")
    await queries.add_member(conn, user.org_id, project_id, body.profile_id)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "project",
        project_id,
        "add_member",
        after={"profile_id": body.profile_id, "role": "collaborator"},
    )
    members = await queries.list_members(conn, user.org_id, project_id)
    return to_out(project, members)


@router.delete(
    "/{project_id}/members/{profile_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def remove_member(
    project_id: UUID, profile_id: UUID, user: User, conn: Conn
) -> Response:
    _, members = await load_editable(conn, user, project_id)
    member = next((m for m in members if m["profile_id"] == profile_id), None)
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a member")
    if member["role"] == "owner":
        raise HTTPException(status.HTTP_409_CONFLICT, "Cannot remove the owner")
    await queries.remove_member(conn, user.org_id, project_id, profile_id)
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "project",
        project_id,
        "remove_member",
        before={"profile_id": profile_id, "role": member["role"]},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
