"""Company list upload: a CSV of companies added to one project.

The browser posts the file as text and it is parsed here with the stdlib csv
module, so every row is validated by the same CompanyIn as a single add.
"""

import csv
import io
import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncConnection

from app.audit import write_audits
from app.auth import CurrentUser, get_current_user
from app.db import get_conn
from app.features.companies import queries
from app.features.companies.schemas import (
    CompanyImport,
    CompanyIn,
    ImportResult,
    ImportSkip,
)
from app.features.demo.limits import wrong_server
from app.features.exclusions import queries as exclusion_queries
from app.features.projects.routes import load_editable
from app.features.runs import queries as run_queries

logger = logging.getLogger(__name__)

router = APIRouter(tags=["companies"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

MAX_ROWS = 1000
# Columns read from the file; any other column is ignored.
COLUMNS = (
    "name",
    "domain",
    "website",
    "careers_url",
    "linkedin_url",
    "hq_location",
    "sector",
)


def header_key(value: str) -> str:
    # "Careers URL" and "careers_url" name the same column.
    return "_".join(value.strip().lower().split())


def first_error(err: ValidationError) -> str:
    detail = err.errors()[0]
    field = ".".join(str(part) for part in detail["loc"])
    message = detail["msg"].removeprefix("Value error, ")
    return f"{field}: {message}" if field else message


def parse_company_csv(
    text: str,
) -> tuple[list[tuple[int, CompanyIn]], list[ImportSkip]]:
    # Returns valid companies with their row numbers, and the rows skipped as
    # invalid or repeated. Raises ValueError when the file itself is unusable.
    reader = csv.reader(io.StringIO(text.removeprefix("﻿")))
    header = next(reader, None)
    keys = [header_key(cell) for cell in header or []]
    if "name" not in keys or not {"domain", "website"} & set(keys):
        raise ValueError("The first row needs a name column and a domain or website")
    companies: list[tuple[int, CompanyIn]] = []
    skipped: list[ImportSkip] = []
    seen: set[str] = set()
    for row, cells in enumerate(reader, start=2):
        if not any(cell.strip() for cell in cells):
            continue
        if len(companies) + len(skipped) >= MAX_ROWS:
            raise ValueError(f"At most {MAX_ROWS} companies per upload")
        record = {
            key: cell.strip()
            for key, cell in zip(keys, cells, strict=False)
            if key in COLUMNS and cell.strip()
        }
        if "domain" not in record and "website" in record:
            record["domain"] = record["website"]
        value = record.get("name") or record.get("domain") or ""
        try:
            company = CompanyIn(**record)
        except ValidationError as err:
            skipped.append(ImportSkip(row=row, value=value, reason=first_error(err)))
            continue
        if company.domain in seen:
            reason = f"Repeats {company.domain} from an earlier row"
            skipped.append(ImportSkip(row=row, value=value, reason=reason))
            continue
        seen.add(company.domain)
        companies.append((row, company))
    return companies, skipped


def skip(row: int, company: CompanyIn, reason: str) -> ImportSkip:
    return ImportSkip(row=row, value=company.name, reason=reason)


@router.post("/projects/{project_id}/companies/import")
async def import_companies(
    project_id: UUID, body: CompanyImport, user: User, conn: Conn
) -> ImportResult:
    # Same rules as a single add, but a fixed handful of queries per upload
    # however many rows it has.
    await load_editable(conn, user, project_id)
    try:
        rows, skipped = parse_company_csv(body.csv)
    except ValueError as err:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(err)) from err
    org_id = user.org_id
    existing = await queries.find_companies_by_domains(
        conn, org_id, [company.domain for _, company in rows]
    )
    # A row on an alias domain belongs to that company's main domain.
    main = {d: c["domain"] for d, c in existing.items()}
    excluded_domains, excluded_names = await exclusion_queries.find_excluded(
        conn,
        org_id,
        {company.domain for _, company in rows} | set(main.values()),
        {company.name for _, company in rows},
    )
    linked = await queries.list_linked_company_ids(
        conn, org_id, project_id, [c["id"] for c in existing.values()]
    )
    counts = {"already_in_project": 0, "excluded": 0}
    first_row: dict[str, int] = {}
    to_add: list[dict] = []
    for row, company in rows:
        domain = main.get(company.domain, company.domain)
        found = existing.get(company.domain)
        if (
            company.domain in excluded_domains
            or domain in excluded_domains
            or company.name.lower() in excluded_names
        ):
            counts["excluded"] += 1
            skipped.append(skip(row, company, "On the exclusion list"))
        elif found and found["id"] in linked:
            counts["already_in_project"] += 1
            skipped.append(skip(row, company, "Already in project"))
        elif domain in first_row:
            reason = f"Same company as row {first_row[domain]}"
            skipped.append(skip(row, company, reason))
        else:
            first_row[domain] = row
            to_add.append({**company.model_dump(exclude_none=True), "domain": domain})
    saved = await queries.upsert_companies(conn, org_id, to_add)
    company_ids = [saved[values["domain"]]["id"] for values in to_add]
    approved_by = user.user_id if body.status in queries.APPROVED else None
    await queries.link_project_companies(
        conn, org_id, project_id, company_ids, body.status, approved_by
    )
    audit_extra = {"status": body.status, "bulk": True}
    await write_audits(
        conn,
        org_id,
        user.user_id,
        "project_company",
        "add",
        [
            (company_id, {"project_id": project_id, **values, **audit_extra})
            for company_id, values in zip(company_ids, to_add, strict=True)
        ],
    )
    # New rows get their details filled (website, Exa, Companies House).
    # Not on a server whose worker would never run it (demo/server.py).
    enrich_queued = (
        bool(company_ids)
        and wrong_server(user.org_is_demo) is None
        and (
            await run_queries.create_run(
                conn,
                org_id,
                project_id,
                user.user_id,
                "enrich",
                {"company_ids": [str(i) for i in company_ids]},
            )
            is not None
        )
    )
    logger.info(
        "Imported companies to project %s: %d added, %d skipped, enrich queued %s",
        project_id,
        len(to_add),
        len(skipped),
        enrich_queued,
    )
    return ImportResult(
        added=len(to_add),
        **counts,
        skipped=sorted(skipped, key=lambda s: s.row),
        enrich_queued=enrich_queued,
    )
