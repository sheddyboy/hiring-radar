"""Consultant corrections to vacancy fields. They live in vacancies.corrections,
apart from the feed values a refresh writes, and overlay them on read and in
scoring, so a refresh never reverts a correction."""

import logging
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audit
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.vacancies import queries
from app.features.vacancies.schemas import VacancyCorrection, VacancyOut

logger = logging.getLogger(__name__)

router = APIRouter(tags=["vacancies"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

# Fields a consultant may correct. Not url: it is the source evidence.
CORRECTABLE = (
    "title",
    "location",
    "workplace_model",
    "employment_type",
    "seniority",
    "closes_at",
)
# Fields whose before and after go into the audit row and the event.
SHOWN = (*CORRECTABLE, "status")


def apply_corrections(row: dict[str, Any]) -> dict[str, Any]:
    # The row as consultants see it, plus which fields were corrected.
    corrections = row.get("corrections") or {}
    values = {key: corrections[key] for key in CORRECTABLE if key in corrections}
    if isinstance(values.get("closes_at"), str):
        values["closes_at"] = datetime.fromisoformat(values["closes_at"])
    return {**row, **values, "corrected_fields": sorted(values)}


def merge(row: dict[str, Any], sent: dict[str, Any]) -> dict[str, Any]:
    # New corrections: a sent value equal to the feed's drops the correction.
    corrections = dict(row["corrections"] or {})
    for field, value in sent.items():
        if value == row[field]:
            corrections.pop(field, None)
        else:
            corrections[field] = value
    return corrections


async def load_vacancy(conn: AsyncConnection, user: CurrentUser, vacancy_id: UUID):
    row = await queries.get_vacancy(conn, user.org_id, vacancy_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vacancy not found")
    return row


async def save(
    conn: AsyncConnection,
    user: CurrentUser,
    row: dict[str, Any],
    action: str,
    corrections: dict[str, Any],
    new_status: str | None = None,
) -> VacancyOut:
    # Writes the edit, its audit row and its 'edited' event, if anything shows
    # differently. Returns the vacancy as consultants now see it.
    old = apply_corrections(row)
    new = apply_corrections(
        {**row, "corrections": corrections, "status": new_status or row["status"]}
    )
    changed = [field for field in SHOWN if old[field] != new[field]]
    if not changed and jsonable_encoder(corrections) == (row["corrections"] or {}):
        return VacancyOut(**old)
    await queries.update_vacancy(conn, user.org_id, row["id"], corrections, new_status)
    # Context, so history can say which role and company a change was about.
    context = {"company_id": row["company_id"], "vacancy_title": old["title"]}
    before = {field: old[field] for field in changed}
    after = {field: new[field] for field in changed}
    await write_audit(
        conn,
        user.org_id,
        user.user_id,
        "vacancy",
        row["id"],
        action,
        before={**context, **before},
        after={**context, **after},
    )
    await queries.add_vacancy_events(
        conn,
        user.org_id,
        [
            {
                "vacancy_id": row["id"],
                "kind": "edited",
                "actor_id": user.user_id,
                "data": {"before": before, "after": after},
            }
        ],
    )
    logger.info("Vacancy %s: %s", row["id"], action)
    return VacancyOut(**apply_corrections(await load_vacancy(conn, user, row["id"])))


@router.patch("/vacancies/{vacancy_id}")
async def correct(
    vacancy_id: UUID, body: VacancyCorrection, user: User, conn: Conn
) -> VacancyOut:
    # Vacancies are org-wide, like companies, so any member may correct one.
    row = await load_vacancy(conn, user, vacancy_id)
    sent = body.model_dump(exclude_unset=True)
    new_status = sent.pop("status", None)
    if new_status is not None and row["source"] != "manual":
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Only manually added roles can change status; feeds decide the rest",
        )
    return await save(conn, user, row, "correct", merge(row, sent), new_status)


@router.delete("/vacancies/{vacancy_id}/corrections")
async def reset(vacancy_id: UUID, user: User, conn: Conn) -> VacancyOut:
    # Back to the source's values for every corrected field.
    row = await load_vacancy(conn, user, vacancy_id)
    return await save(conn, user, row, "reset_corrections", {})
