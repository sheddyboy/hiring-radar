from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import (
    ColumnElement,
    Select,
    and_,
    case,
    exists,
    func,
    insert,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import get_settings
from app.features.companies.tables import companies, project_companies
from app.features.projects.tables import projects
from app.features.signals.tables import company_signals
from app.features.vacancies.schemas import FILTER_REASON
from app.features.vacancies.tables import project_vacancies, vacancies, vacancy_events

# Project company statuses whose vacancies are refreshed.
MONITORED = ("monitoring", "priority")
# Job fields a refresh writes: the job dict every source returns, plus the
# seniority refresh derives from the title.
JOB_FIELDS = (
    "url",
    "title",
    "location",
    "workplace_model",
    "employment_type",
    "posted_at",
    "closes_at",
    "description_extract",
    "seniority",
)
# A change to any of these is a real change: it earns a 'changed' event and
# moves changed_at, so projects rescore the role. A new closing date is stored
# but is not a change to the role itself.
TRACKED = ("title", "url", "location", "workplace_model", "employment_type")
# Source of roles a consultant adds by hand. No feed lists them, so refresh
# never closes them and they are never verified_live.
MANUAL = "manual"
# Source of roles found through web search (slice 19). Never verified_live, and
# no feed closes them: they close after a while unseen by search.
SEARCH = "search"
# Statuses the project list's "open" filter shows: unverified covers search
# roles nothing has confirmed (slice 19), shown with their status.
OPEN = ("verified_live", "possibly_live", "unverified")
# Search roles still worth scoring and showing.
SEARCH_OPEN = ("possibly_live", "unverified")
# Keeps one insert well under Postgres' bind parameter limit on big boards.
CHUNK = 500


def is_monitored() -> ColumnElement[bool]:
    return project_companies.c.status.in_(MONITORED)


async def list_monitored_companies(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    company_ids: list[UUID] | None = None,
) -> list[dict]:
    # All the project's monitored companies, or only those of them named.
    pc = project_companies
    stmt = (
        select(companies)
        .join(pc, pc.c.company_id == companies.c.id)
        .where(
            pc.c.org_id == org_id,
            companies.c.org_id == org_id,
            pc.c.project_id == project_id,
            is_monitored(),
        )
        .order_by(companies.c.name)
    )
    if company_ids is not None:
        stmt = stmt.where(companies.c.id.in_(company_ids))
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def list_monitoring_projects(
    conn: AsyncConnection, org_id: UUID, company_ids: list[UUID]
) -> list[dict]:
    # Active projects monitoring any of the companies, so a company's own
    # refresh can score its roles for each of them.
    pc = project_companies
    stmt = (
        select(projects)
        .where(
            projects.c.org_id == org_id,
            projects.c.status == "active",
            select(pc.c.project_id)
            .where(
                pc.c.project_id == projects.c.id,
                pc.c.org_id == org_id,
                pc.c.company_id.in_(company_ids),
                is_monitored(),
            )
            .exists(),
        )
        .order_by(projects.c.name)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def list_company_vacancies(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, status: str | None = None
) -> list[dict]:
    stmt = select(vacancies).where(
        vacancies.c.org_id == org_id, vacancies.c.company_id == company_id
    )
    if status is not None:
        stmt = stmt.where(vacancies.c.status == status)
    stmt = stmt.order_by(vacancies.c.first_seen_at.desc(), vacancies.c.title)
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def list_company_vacancies_for_project(
    conn: AsyncConnection,
    org_id: UUID,
    company_id: UUID,
    project_id: UUID,
    status: str | None = None,
) -> list[dict]:
    # Every role of the company, with its score for the project when it has
    # one. relevance_score is null for roles the project has not scored.
    pv = project_vacancies
    stmt = (
        select(
            *vacancies.c,
            pv.c.relevance_score,
            func.coalesce(pv.c.score_reasons, text("'[]'::jsonb")).label(
                "score_reasons"
            ),
        )
        .outerjoin(
            pv,
            (pv.c.vacancy_id == vacancies.c.id)
            & (pv.c.project_id == project_id)
            & (pv.c.org_id == org_id),
        )
        .where(vacancies.c.org_id == org_id, vacancies.c.company_id == company_id)
    )
    if status is not None:
        stmt = stmt.where(vacancies.c.status == status)
    stmt = stmt.order_by(vacancies.c.first_seen_at.desc(), vacancies.c.title)
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def upsert_vacancies(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, jobs: list[dict[str, Any]]
) -> dict[tuple[str, str], UUID]:
    # Every fetched job is live now: reruns update the same row, and a closed
    # role that is back in the feed reopens. Returns ids by (source, job id).
    ids: dict[tuple[str, str], UUID] = {}
    for start in range(0, len(jobs), CHUNK):
        rows = [
            {
                "org_id": org_id,
                "company_id": company_id,
                "source": job["source"],
                "source_job_id": job["source_job_id"],
                **{field: job[field] for field in JOB_FIELDS},
                "status": "verified_live",
                "last_verified_at": func.now(),
            }
            for job in jobs[start : start + CHUNK]
        ]
        stmt = pg_insert(vacancies).values(rows)
        changed = or_(
            *(vacancies.c[f].is_distinct_from(stmt.excluded[f]) for f in TRACKED)
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["company_id", "source", "source_job_id"],
            set_={
                **{field: stmt.excluded[field] for field in JOB_FIELDS},
                "status": "verified_live",
                "last_verified_at": func.now(),
                "changed_at": case((changed, func.now()), else_=vacancies.c.changed_at),
                "updated_at": func.now(),
            },
        ).returning(vacancies.c.id, vacancies.c.source, vacancies.c.source_job_id)
        for row in (await conn.execute(stmt)).mappings():
            ids[(row["source"], row["source_job_id"])] = row["id"]
    return ids


async def upsert_search_roles(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, jobs: list[dict[str, Any]]
) -> dict[tuple[str, str], UUID]:
    # Each job carries its own status (possibly_live or unverified) and agency
    # flag. Seen now, never verified: last_verified_at stays as it was. Search
    # keys never collide with feed rows, so a verified_live role is untouched.
    ids: dict[tuple[str, str], UUID] = {}
    for start in range(0, len(jobs), CHUNK):
        rows = [
            {
                "org_id": org_id,
                "company_id": company_id,
                "source": SEARCH,
                "source_job_id": job["source_job_id"],
                **{field: job[field] for field in JOB_FIELDS},
                "status": job["status"],
                "is_agency_ad": job["is_agency_ad"],
                "last_seen_at": func.now(),
            }
            for job in jobs[start : start + CHUNK]
        ]
        stmt = pg_insert(vacancies).values(rows)
        changed = or_(
            *(vacancies.c[f].is_distinct_from(stmt.excluded[f]) for f in TRACKED)
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["company_id", "source", "source_job_id"],
            set_={
                **{field: stmt.excluded[field] for field in JOB_FIELDS},
                "status": stmt.excluded.status,
                "is_agency_ad": stmt.excluded.is_agency_ad,
                "last_seen_at": func.now(),
                "changed_at": case((changed, func.now()), else_=vacancies.c.changed_at),
                "updated_at": func.now(),
            },
        ).returning(vacancies.c.id, vacancies.c.source, vacancies.c.source_job_id)
        for row in (await conn.execute(stmt)).mappings():
            ids[(row["source"], row["source_job_id"])] = row["id"]
    return ids


async def close_unseen_search_roles(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, before: datetime
) -> list[UUID]:
    # Open search roles no search has returned since before. Returns their ids.
    stmt = (
        update(vacancies)
        .where(
            vacancies.c.org_id == org_id,
            vacancies.c.company_id == company_id,
            vacancies.c.source == SEARCH,
            vacancies.c.status != "closed",
            vacancies.c.last_seen_at < before,
        )
        .values(status="closed", updated_at=func.now())
        .returning(vacancies.c.id)
    )
    return [row.id for row in await conn.execute(stmt)]


async def set_duplicate_of(
    conn: AsyncConnection, org_id: UUID, vacancy_id: UUID, target: UUID | None
) -> None:
    # Not a change to the role itself, so changed_at stays.
    stmt = (
        update(vacancies)
        .where(vacancies.c.org_id == org_id, vacancies.c.id == vacancy_id)
        .values(duplicate_of=target, updated_at=func.now())
    )
    await conn.execute(stmt)


async def close_vacancies(
    conn: AsyncConnection, org_id: UUID, vacancy_ids: list[UUID]
) -> None:
    if not vacancy_ids:
        return
    stmt = (
        update(vacancies)
        .where(vacancies.c.org_id == org_id, vacancies.c.id.in_(vacancy_ids))
        .values(status="closed", updated_at=func.now())
    )
    await conn.execute(stmt)


async def add_vacancy_events(
    conn: AsyncConnection, org_id: UUID, events: list[dict[str, Any]]
) -> None:
    # Each event: vacancy_id, kind, data and optionally actor_id (null = system).
    for start in range(0, len(events), CHUNK):
        rows = [
            {**event, "org_id": org_id, "data": jsonable_encoder(event.get("data", {}))}
            for event in events[start : start + CHUNK]
        ]
        await conn.execute(insert(vacancy_events).values(rows))


async def list_scoring_candidates(
    conn: AsyncConnection, org_id: UUID, project_id: UUID
) -> list[dict]:
    # Live roles at the project's monitored companies that have no score for
    # this project yet, changed since they were scored, were scored before
    # the project's criteria last changed, or whose company has news signals
    # found since. scored_at is null when unscored.
    pc, pv = project_companies, project_vacancies
    # Only news recent enough for scoring to see it, or the rescore is wasted.
    recent_from = datetime.now(UTC) - timedelta(days=get_settings().signals_recent_days)
    new_signal = exists().where(
        company_signals.c.org_id == org_id,
        company_signals.c.company_id == vacancies.c.company_id,
        company_signals.c.created_at > pv.c.scored_at,
        company_signals.c.published_at >= recent_from,
    )
    stmt = (
        select(
            *vacancies.c,
            companies.c.name.label("company_name"),
            pv.c.scored_at,
        )
        .join(companies, companies.c.id == vacancies.c.company_id)
        .join(
            pc,
            (pc.c.company_id == vacancies.c.company_id)
            & (pc.c.project_id == project_id),
        )
        .join(projects, projects.c.id == pc.c.project_id)
        .outerjoin(
            pv,
            (pv.c.vacancy_id == vacancies.c.id) & (pv.c.project_id == project_id),
        )
        .where(
            vacancies.c.org_id == org_id,
            companies.c.org_id == org_id,
            pc.c.org_id == org_id,
            projects.c.org_id == org_id,
            is_monitored(),
            or_(
                vacancies.c.status == "verified_live",
                # Search roles too (slice 19), but not ones repeating a role.
                and_(
                    vacancies.c.source == SEARCH,
                    vacancies.c.status.in_(SEARCH_OPEN),
                    vacancies.c.duplicate_of.is_(None),
                ),
            ),
            # New, changed since scored, scored before its current score parts
            # (no role_fit part, added after slice 17's first five), or scored
            # before the
            # criteria last changed, so old scores catch up; or the company has
            # a signal found since it was scored, which may change its demand.
            or_(
                pv.c.vacancy_id.is_(None),
                vacancies.c.changed_at > pv.c.scored_at,
                ~pv.c.score_dimensions.contains([{"dimension": "role_fit"}]),
                pv.c.scored_at < projects.c.criteria_changed_at,
                new_signal,
            ),
        )
        .order_by(companies.c.name, vacancies.c.first_seen_at)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def upsert_project_vacancies(
    conn: AsyncConnection, org_id: UUID, project_id: UUID, rows: list[dict[str, Any]]
) -> None:
    # Each row: vacancy_id, relevance_score, score_reasons, optional
    # score_dimensions. A rescore replaces the score only; review_status and
    # own_role are the consultant's.
    if not rows:
        return
    values = [
        {
            **row,
            "org_id": org_id,
            "project_id": project_id,
            "score_reasons": jsonable_encoder(row["score_reasons"]),
            "score_dimensions": jsonable_encoder(row.get("score_dimensions", [])),
        }
        for row in rows
    ]
    stmt = pg_insert(project_vacancies).values(values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["project_id", "vacancy_id"],
        set_={
            "relevance_score": stmt.excluded.relevance_score,
            "score_reasons": stmt.excluded.score_reasons,
            "score_dimensions": stmt.excluded.score_dimensions,
            "scored_at": func.now(),
            "updated_at": func.now(),
        },
    )
    await conn.execute(stmt)


def project_vacancy_select(org_id: UUID, project_id: UUID) -> Select:
    pv = project_vacancies
    return (
        select(
            *vacancies.c,
            companies.c.name.label("company_name"),
            pv.c.project_id,
            pv.c.relevance_score,
            pv.c.score_reasons,
            pv.c.score_dimensions,
            pv.c.own_role,
            pv.c.review_status,
            pv.c.scored_at,
        )
        .join(vacancies, vacancies.c.id == pv.c.vacancy_id)
        .join(companies, companies.c.id == vacancies.c.company_id)
        .where(
            pv.c.org_id == org_id,
            vacancies.c.org_id == org_id,
            companies.c.org_id == org_id,
            pv.c.project_id == project_id,
            # A search role repeating another role is hidden (slice 19).
            vacancies.c.duplicate_of.is_(None),
        )
    )


async def list_project_vacancies(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    min_score: int,
    status: str | None = None,
    review_status: str | None = None,
    source: str = "all",
) -> list[dict]:
    pv = project_vacancies
    stmt = project_vacancy_select(org_id, project_id).where(
        pv.c.relevance_score >= min_score
    )
    if status == "open":
        stmt = stmt.where(vacancies.c.status.in_(OPEN))
    elif status is not None:
        stmt = stmt.where(vacancies.c.status == status)
    if review_status is not None:
        stmt = stmt.where(pv.c.review_status == review_status)
    # confirmed: from the company's own feed or added by hand; search: found
    # by search only.
    if source == "confirmed":
        stmt = stmt.where(vacancies.c.source != SEARCH)
    elif source == "search":
        stmt = stmt.where(vacancies.c.source == SEARCH)
    stmt = stmt.order_by(
        pv.c.relevance_score.desc(), vacancies.c.posted_at.desc().nulls_last()
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def count_project_vacancies(
    conn: AsyncConnection, org_id: UUID, project_id: UUID, min_score: int
) -> dict[str, int]:
    # Open scored roles, split at the threshold the project list hides below;
    # the hidden ones split again into those the project's rules ruled out
    # (never scored by the LLM) and those scored below the threshold.
    score = project_vacancies.c.relevance_score
    first_reason = project_vacancies.c.score_reasons[0]["reason"].astext
    ruled = first_reason.startswith(FILTER_REASON)
    stmt = (
        project_vacancy_select(org_id, project_id)
        .with_only_columns(
            func.count().filter(score >= min_score).label("shown"),
            func.count().filter(score < min_score, ruled).label("ruled_out"),
            func.count()
            .filter(score < min_score, or_(~ruled, first_reason.is_(None)))
            .label("below_threshold"),
        )
        .where(vacancies.c.status.in_(OPEN))
    )
    row = (await conn.execute(stmt)).mappings().one()
    return {
        "shown": row["shown"],
        "ruled_out": row["ruled_out"],
        "below_threshold": row["below_threshold"],
    }


async def get_project_vacancy(
    conn: AsyncConnection, org_id: UUID, project_id: UUID, vacancy_id: UUID
) -> dict | None:
    stmt = project_vacancy_select(org_id, project_id).where(
        vacancies.c.id == vacancy_id
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def update_project_vacancy(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    vacancy_id: UUID,
    values: dict[str, Any],
) -> None:
    # values: review_status and/or own_role, the consultant's fields.
    pv = project_vacancies
    stmt = (
        update(pv)
        .where(
            pv.c.org_id == org_id,
            pv.c.project_id == project_id,
            pv.c.vacancy_id == vacancy_id,
        )
        .values(**values, updated_at=func.now())
    )
    await conn.execute(stmt)


async def get_vacancy(
    conn: AsyncConnection, org_id: UUID, vacancy_id: UUID
) -> dict | None:
    stmt = select(vacancies).where(
        vacancies.c.org_id == org_id, vacancies.c.id == vacancy_id
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def update_vacancy(
    conn: AsyncConnection,
    org_id: UUID,
    vacancy_id: UUID,
    corrections: dict[str, Any],
    status: str | None = None,
) -> None:
    # A consultant's edit. changed_at moves so every project rescores the role
    # with the corrected values; status is only ever set on manual roles.
    values: dict[str, Any] = {
        "corrections": jsonable_encoder(corrections),
        "changed_at": func.now(),
        "updated_at": func.now(),
    }
    if status is not None:
        values["status"] = status
    stmt = (
        update(vacancies)
        .where(vacancies.c.org_id == org_id, vacancies.c.id == vacancy_id)
        .values(**values)
    )
    await conn.execute(stmt)


async def find_vacancy_by_url(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, url: str
) -> dict | None:
    stmt = select(vacancies).where(
        vacancies.c.org_id == org_id,
        vacancies.c.company_id == company_id,
        vacancies.c.url == url,
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def insert_vacancy(
    conn: AsyncConnection, org_id: UUID, values: dict[str, Any]
) -> UUID:
    stmt = insert(vacancies).values(**values, org_id=org_id).returning(vacancies.c.id)
    return (await conn.execute(stmt)).scalar_one()
