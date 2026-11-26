from typing import Any
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from sqlalchemy import (
    Select,
    and_,
    delete,
    func,
    literal,
    literal_column,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.features.companies.contact_text import strip_contact_details
from app.features.companies.tables import (
    companies,
    company_aliases,
    evidence,
    project_companies,
)

# Columns discovery may fill in. On rerun they only fill blanks, so a value a
# consultant corrected is never overwritten by a later AI guess.
FILLABLE = (
    "website",
    "linkedin_url",
    "hq_location",
    "sector",
    "summary",
    "size_band",
    "funding_note",
    "funding_stage",
    "funding_date",
    "operating_geographies",
    "companies_house_number",
    "careers_url",
    "ats_provider",
    "ats_board",
)

# Keeps one bulk insert well under Postgres' bind parameter limit.
CHUNK = 500

# Moving a company into these statuses counts as a consultant approving it.
APPROVED = ("monitoring", "priority")


async def find_company_by_domain(
    conn: AsyncConnection, org_id: UUID, domain: str
) -> dict | None:
    # Matches the main domain or any alias, so brands resolve to one company.
    alias_ids = select(company_aliases.c.company_id).where(
        company_aliases.c.org_id == org_id, company_aliases.c.alias_domain == domain
    )
    stmt = select(companies).where(
        companies.c.org_id == org_id,
        or_(companies.c.domain == domain, companies.c.id.in_(alias_ids)),
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def upsert_company(
    conn: AsyncConnection, org_id: UUID, values: dict[str, Any]
) -> tuple[dict, bool]:
    # Returns (company, created). values["domain"] must already be canonical.
    existing = await find_company_by_domain(conn, org_id, values["domain"])
    if existing is not None:
        # Alias hit: upsert against the company's main domain instead.
        values = {**values, "domain": existing["domain"]}
    stmt = insert(companies).values(org_id=org_id, **values)
    fill = {
        col: func.coalesce(companies.c[col], stmt.excluded[col])
        for col in FILLABLE
        if col in values
    }
    stmt = stmt.on_conflict_do_update(
        index_elements=["org_id", "domain"],
        set_={**fill, "updated_at": func.now()},
    ).returning(*companies.c, literal_column("(xmax = 0)").label("created"))
    row = dict((await conn.execute(stmt)).mappings().one())
    created = row.pop("created")
    return row, created


async def find_companies_by_domains(
    conn: AsyncConnection, org_id: UUID, domains: list[str]
) -> dict[str, dict]:
    # Batch form of find_company_by_domain: maps each domain that is a main
    # domain or an alias to its company.
    if not domains:
        return {}
    alias = company_aliases
    stmt = (
        select(companies, alias.c.alias_domain)
        .outerjoin(
            alias,
            and_(
                alias.c.company_id == companies.c.id,
                alias.c.org_id == org_id,
                alias.c.alias_domain.in_(domains),
            ),
        )
        .where(
            companies.c.org_id == org_id,
            or_(companies.c.domain.in_(domains), alias.c.alias_domain.is_not(None)),
        )
    )
    found: dict[str, dict] = {}
    for row in (await conn.execute(stmt)).mappings():
        company = {key: row[key] for key in companies.c.keys()}
        if company["domain"] in domains:
            found[company["domain"]] = company
        if row["alias_domain"]:
            found[row["alias_domain"]] = company
    return found


async def upsert_companies(
    conn: AsyncConnection, org_id: UUID, rows: list[dict[str, Any]]
) -> dict[str, dict]:
    # Batch form of upsert_company for main domains that are each listed once.
    # Existing companies only get blanks filled. Returns companies by domain.
    saved: dict[str, dict] = {}
    for start in range(0, len(rows), CHUNK):
        values = [
            {"org_id": org_id, "name": row["name"], "domain": row["domain"]}
            | {col: row.get(col) for col in FILLABLE}
            for row in rows[start : start + CHUNK]
        ]
        stmt = insert(companies).values(values)
        stmt = stmt.on_conflict_do_update(
            index_elements=["org_id", "domain"],
            set_={
                **{
                    col: func.coalesce(companies.c[col], stmt.excluded[col])
                    for col in FILLABLE
                },
                "updated_at": func.now(),
            },
        ).returning(*companies.c)
        for company in (await conn.execute(stmt)).mappings():
            saved[company["domain"]] = dict(company)
    return saved


async def list_linked_company_ids(
    conn: AsyncConnection, org_id: UUID, project_id: UUID, company_ids: list[UUID]
) -> set[UUID]:
    if not company_ids:
        return set()
    pc = project_companies
    stmt = select(pc.c.company_id).where(
        pc.c.org_id == org_id,
        pc.c.project_id == project_id,
        pc.c.company_id.in_(company_ids),
    )
    return set((await conn.execute(stmt)).scalars())


async def link_project_companies(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    company_ids: list[UUID],
    status: str,
    approved_by: UUID | None,
) -> None:
    # Consultant-added links in one statement; existing links are left alone.
    if not company_ids:
        return
    rows = [
        {
            "org_id": org_id,
            "project_id": project_id,
            "company_id": company_id,
            "added_by": "user",
            "status": status,
            "approved_by": approved_by,
        }
        for company_id in company_ids
    ]
    for start in range(0, len(rows), CHUNK):
        stmt = (
            insert(project_companies)
            .values(rows[start : start + CHUNK])
            .on_conflict_do_nothing(index_elements=["project_id", "company_id"])
        )
        await conn.execute(stmt)


async def add_alias(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, alias_domain: str, kind: str
) -> bool:
    # False if the alias already points at a company in this org.
    stmt = (
        insert(company_aliases)
        .values(
            org_id=org_id, company_id=company_id, alias_domain=alias_domain, kind=kind
        )
        .on_conflict_do_nothing(index_elements=["org_id", "alias_domain"])
        .returning(company_aliases.c.alias_domain)
    )
    return (await conn.execute(stmt)).first() is not None


async def delete_alias(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, alias_domain: str
) -> dict | None:
    stmt = (
        delete(company_aliases)
        .where(
            company_aliases.c.org_id == org_id,
            company_aliases.c.company_id == company_id,
            company_aliases.c.alias_domain == alias_domain,
        )
        .returning(company_aliases.c.alias_domain, company_aliases.c.kind)
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def link_project_company(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    company_id: UUID,
    added_by: str,
    fit_score: int | None = None,
    fit_reasons: list[dict] | None = None,
    exa_item_id: str | None = None,
    review_flags: list[dict] | None = None,
) -> bool:
    # Never touches an existing link, so a consultant's status is kept on rerun.
    # Returns True if the company was newly added to the project.
    stmt = (
        insert(project_companies)
        .values(
            org_id=org_id,
            project_id=project_id,
            company_id=company_id,
            added_by=added_by,
            fit_score=fit_score,
            fit_reasons=jsonable_encoder(fit_reasons or []),
            exa_item_id=exa_item_id,
            review_flags=jsonable_encoder(review_flags or []),
        )
        .on_conflict_do_nothing(index_elements=["project_id", "company_id"])
        .returning(project_companies.c.company_id)
    )
    return (await conn.execute(stmt)).first() is not None


async def add_review_flags(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    company_id: UUID,
    flags: list[dict],
) -> None:
    # Appends, so earlier flags stay as history.
    if not flags:
        return
    stmt = (
        update(project_companies)
        .where(
            project_companies.c.org_id == org_id,
            project_companies.c.project_id == project_id,
            project_companies.c.company_id == company_id,
        )
        .values(
            review_flags=project_companies.c.review_flags.op("||")(
                literal(jsonable_encoder(flags), JSONB)
            ),
            updated_at=func.now(),
        )
    )
    await conn.execute(stmt)


async def add_evidence(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, items: list[dict[str, Any]]
) -> int:
    # Returns how many new pieces were stored; repeats of a source_url are skipped.
    if not items:
        return 0
    # Every extract loses any sentence with an email or phone number first.
    rows = [
        {
            **item,
            "extract": strip_contact_details(item["extract"]),
            "org_id": org_id,
            "company_id": company_id,
        }
        for item in items
    ]
    stmt = (
        insert(evidence)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["company_id", "source_url"])
        .returning(evidence.c.id)
    )
    return len((await conn.execute(stmt)).all())


def project_company_select(org_id: UUID, project_id: UUID) -> Select:
    pc = project_companies
    return (
        select(
            *companies.c,
            pc.c.project_id,
            pc.c.status,
            pc.c.fit_score,
            pc.c.fit_reasons,
            pc.c.added_by,
            pc.c.approved_by,
            pc.c.review_flags,
            pc.c.created_at.label("added_at"),
            pc.c.updated_at.label("status_updated_at"),
        )
        .join(companies, companies.c.id == pc.c.company_id)
        .where(
            pc.c.org_id == org_id,
            companies.c.org_id == org_id,
            pc.c.project_id == project_id,
        )
    )


async def list_project_companies(
    conn: AsyncConnection, org_id: UUID, project_id: UUID, status: str | None = None
) -> list[dict]:
    stmt = project_company_select(org_id, project_id)
    if status is not None:
        stmt = stmt.where(project_companies.c.status == status)
    stmt = stmt.order_by(
        project_companies.c.fit_score.desc().nulls_last(), companies.c.name
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def get_project_company(
    conn: AsyncConnection, org_id: UUID, project_id: UUID, company_id: UUID
) -> dict | None:
    stmt = project_company_select(org_id, project_id).where(
        companies.c.id == company_id
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def update_project_company_status(
    conn: AsyncConnection,
    org_id: UUID,
    project_id: UUID,
    company_id: UUID,
    status: str,
    actor_id: UUID,
) -> bool:
    values: dict[str, Any] = {"status": status, "updated_at": func.now()}
    if status in APPROVED:
        values["approved_by"] = actor_id
    stmt = (
        update(project_companies)
        .where(
            project_companies.c.org_id == org_id,
            project_companies.c.project_id == project_id,
            project_companies.c.company_id == company_id,
        )
        .values(**values)
        .returning(project_companies.c.company_id)
    )
    return (await conn.execute(stmt)).first() is not None


async def set_company_careers_url(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, careers_url: str
) -> None:
    # A careers page refresh found on the company's site. Only fills a blank,
    # so a URL from a consultant or a CSV is never replaced.
    stmt = (
        update(companies)
        .where(
            companies.c.org_id == org_id,
            companies.c.id == company_id,
            companies.c.careers_url.is_(None),
        )
        .values(careers_url=careers_url, updated_at=func.now())
    )
    await conn.execute(stmt)


async def set_company_ats(
    conn: AsyncConnection,
    org_id: UUID,
    company_id: UUID,
    provider: str,
    board: str,
    origin: str,
) -> None:
    # A board refresh found: origin is 'detected' or 'probed'. Only fills a
    # blank, so an ATS a consultant corrected is never replaced.
    stmt = (
        update(companies)
        .where(
            companies.c.org_id == org_id,
            companies.c.id == company_id,
            companies.c.ats_provider.is_(None),
        )
        .values(
            ats_provider=provider,
            ats_board=board,
            ats_origin=origin,
            updated_at=func.now(),
        )
    )
    await conn.execute(stmt)


async def clear_company_ats(
    conn: AsyncConnection, org_id: UUID, company_id: UUID
) -> None:
    # Drops a board refresh found once it has gone, so the next lookup starts
    # fresh. The origin check is in the query, so a board a consultant set in
    # the meantime is never cleared.
    stmt = (
        update(companies)
        .where(
            companies.c.org_id == org_id,
            companies.c.id == company_id,
            companies.c.ats_origin.is_distinct_from("consultant"),
        )
        .values(
            ats_provider=None, ats_board=None, ats_origin=None, updated_at=func.now()
        )
    )
    await conn.execute(stmt)


async def update_company_ats(
    conn: AsyncConnection,
    org_id: UUID,
    company_id: UUID,
    provider: str | None,
    board: str | None,
) -> None:
    # A consultant's choice, so it replaces whatever detection saved. Clearing
    # it lets refresh detect and probe again.
    stmt = (
        update(companies)
        .where(companies.c.org_id == org_id, companies.c.id == company_id)
        .values(
            ats_provider=provider,
            ats_board=board,
            ats_origin="consultant" if provider else None,
            updated_at=func.now(),
        )
    )
    await conn.execute(stmt)


async def update_company_refresh_frequency(
    conn: AsyncConnection, org_id: UUID, company_id: UUID, frequency: str
) -> None:
    stmt = (
        update(companies)
        .where(companies.c.org_id == org_id, companies.c.id == company_id)
        .values(refresh_frequency=frequency, updated_at=func.now())
    )
    await conn.execute(stmt)


async def set_roles_searched(
    conn: AsyncConnection, org_id: UUID, company_id: UUID
) -> None:
    # A refresh searched the web for its roles (slice 19); not an edit.
    stmt = (
        update(companies)
        .where(companies.c.org_id == org_id, companies.c.id == company_id)
        .values(roles_searched_at=func.now())
    )
    await conn.execute(stmt)


async def set_company_refreshed(
    conn: AsyncConnection, org_id: UUID, company_id: UUID
) -> None:
    # A refresh run reached the company, whatever it found. Not an edit, so
    # updated_at stays.
    stmt = (
        update(companies)
        .where(companies.c.org_id == org_id, companies.c.id == company_id)
        .values(last_refreshed_at=func.now())
    )
    await conn.execute(stmt)


async def get_company(
    conn: AsyncConnection, org_id: UUID, company_id: UUID
) -> dict | None:
    stmt = select(companies).where(
        companies.c.org_id == org_id, companies.c.id == company_id
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None


async def list_aliases(
    conn: AsyncConnection, org_id: UUID, company_id: UUID
) -> list[dict]:
    stmt = (
        select(company_aliases)
        .where(
            company_aliases.c.org_id == org_id,
            company_aliases.c.company_id == company_id,
        )
        .order_by(company_aliases.c.alias_domain)
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]


async def list_evidence(
    conn: AsyncConnection, org_id: UUID, company_id: UUID
) -> list[dict]:
    stmt = (
        select(evidence)
        .where(evidence.c.org_id == org_id, evidence.c.company_id == company_id)
        .order_by(evidence.c.retrieved_at.desc())
    )
    return [dict(row) for row in (await conn.execute(stmt)).mappings()]
