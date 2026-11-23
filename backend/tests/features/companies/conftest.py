from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app import auth
from app.features.companies import aliases, imports, queries, routes
from app.features.exclusions import queries as exclusion_queries
from app.features.projects import queries as project_queries
from app.features.runs import queries as run_queries
from app.features.schedules import queries as schedule_queries
from tests.tokens import make_token

ORG = uuid4()
OTHER_ORG = uuid4()


class Store:
    """In-memory stand-in for company, project and exclusion queries."""

    def __init__(self) -> None:
        self.profiles: dict[UUID, dict] = {}
        self.projects: dict[UUID, dict] = {}
        self.members: list[dict] = []
        self.companies: dict[UUID, dict] = {}
        self.links: dict[tuple[UUID, UUID], dict] = {}
        self.excluded: set[tuple[UUID, str]] = set()
        # (org_id, alias_domain) -> {company_id, alias_domain, kind}
        self.aliases: dict[tuple[UUID, str], dict] = {}
        self.audit: list[dict] = []
        # (kind, payload) of runs queued; kinds already active refuse a new one.
        self.runs: list[tuple[str, dict]] = []
        self.active_runs: set[str] = set()


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    s = Store()

    async def get_profile(conn, uid):
        return s.profiles.get(uid)

    async def get_project(conn, org_id, pid):
        p = s.projects.get(pid)
        return dict(p) if p and p["org_id"] == org_id else None

    async def list_members(conn, org_id, pid):
        return [m for m in s.members if m["project_id"] == pid]

    async def is_excluded(conn, org_id, domain, name):
        return (org_id, domain) in s.excluded or (org_id, name.lower()) in s.excluded

    async def find_company_by_domain(conn, org_id, domain):
        alias = s.aliases.get((org_id, domain))
        if alias:
            return dict(s.companies[alias["company_id"]])
        return next(
            (
                dict(c)
                for c in s.companies.values()
                if c["org_id"] == org_id and c["domain"] == domain
            ),
            None,
        )

    async def find_companies_by_domains(conn, org_id, domains):
        found = {}
        for domain in domains:
            company = await find_company_by_domain(conn, org_id, domain)
            if company:
                found[domain] = company
        return found

    async def upsert_companies(conn, org_id, rows):
        return {
            row["domain"]: (await upsert_company(conn, org_id, row))[0] for row in rows
        }

    async def list_linked_company_ids(conn, org_id, pid, cids):
        return {
            cid
            for (p, cid), link in s.links.items()
            if p == pid and link["org_id"] == org_id and cid in cids
        }

    async def link_project_companies(conn, org_id, pid, cids, status, approved_by):
        for cid in cids:
            await link_project_company(
                conn, org_id, pid, cid, "user", status=status, approved_by=approved_by
            )

    async def find_excluded(conn, org_id, domains, names):
        return (
            {d for d in domains if (org_id, d) in s.excluded},
            {n.lower() for n in names if (org_id, n.lower()) in s.excluded},
        )

    async def write_audits(conn, org_id, actor_id, entity, action, changes):
        for _, after in changes:
            s.audit.append({"entity": entity, "action": action, "after": after})

    async def add_alias(conn, org_id, cid, alias_domain, kind):
        if (org_id, alias_domain) in s.aliases:
            return False
        s.aliases[(org_id, alias_domain)] = {
            "company_id": cid,
            "alias_domain": alias_domain,
            "kind": kind,
        }
        return True

    async def delete_alias(conn, org_id, cid, alias_domain):
        alias = s.aliases.get((org_id, alias_domain))
        if alias is None or alias["company_id"] != cid:
            return None
        del s.aliases[(org_id, alias_domain)]
        return {"alias_domain": alias_domain, "kind": alias["kind"]}

    async def list_aliases(conn, org_id, cid):
        return sorted(
            (
                {"alias_domain": a["alias_domain"], "kind": a["kind"]}
                for (org, _), a in s.aliases.items()
                if org == org_id and a["company_id"] == cid
            ),
            key=lambda a: a["alias_domain"],
        )

    async def upsert_company(conn, org_id, values):
        existing = await find_company_by_domain(conn, org_id, values["domain"])
        if existing:
            row = s.companies[existing["id"]]
            for key, value in values.items():
                if row.get(key) is None:
                    row[key] = value
            return dict(row), False
        now = datetime.now(UTC)
        row = {col: None for col in queries.FILLABLE}
        row |= {"id": uuid4(), "org_id": org_id, "created_at": now, "updated_at": now}
        row |= {
            "field_sources": {},
            "enriched_at": None,
            "refresh_frequency": "default",
            "last_refreshed_at": None,
        }
        row |= values
        s.companies[row["id"]] = row
        return dict(row), True

    async def link_project_company(
        conn, org_id, pid, cid, added_by, *args, status="new", approved_by=None
    ):
        # Also serves the bulk link below, which passes status and approver.
        if (pid, cid) in s.links:
            return False
        now = datetime.now(UTC)
        s.links[(pid, cid)] = {
            "org_id": org_id,
            "project_id": pid,
            "status": status,
            "fit_score": None,
            "fit_reasons": [],
            "added_by": added_by,
            "approved_by": approved_by,
            "added_at": now,
            "status_updated_at": now,
        }
        return True

    async def get_project_company(conn, org_id, pid, cid):
        link = s.links.get((pid, cid))
        if link is None or link["org_id"] != org_id:
            return None
        return {**s.companies[cid], **link}

    async def list_project_companies(conn, org_id, pid, status=None):
        return [
            {**s.companies[cid], **link}
            for (p, cid), link in s.links.items()
            if p == pid
            and link["org_id"] == org_id
            and status in (None, link["status"])
        ]

    async def update_project_company_status(conn, org_id, pid, cid, status, actor):
        link = s.links[(pid, cid)]
        link["status"] = status
        if status in queries.APPROVED:
            link["approved_by"] = actor
        return True

    async def get_company(conn, org_id, cid):
        c = s.companies.get(cid)
        return dict(c) if c and c["org_id"] == org_id else None

    async def update_company_ats(conn, org_id, cid, provider, board):
        s.companies[cid] |= {"ats_provider": provider, "ats_board": board}

    async def update_company_refresh_frequency(conn, org_id, cid, frequency):
        s.companies[cid] |= {"refresh_frequency": frequency}

    async def get_company_schedule(conn, org_id, cid):
        # Like the real query: host is a project monitoring the company.
        c = s.companies[cid]
        hosts = [
            pid
            for (pid, linked), link in s.links.items()
            if linked == cid and link["status"] in ("monitoring", "priority")
        ]
        return {
            "id": cid,
            "name": c["name"],
            "refresh_frequency": c.get("refresh_frequency", "default"),
            "last_refreshed_at": c.get("last_refreshed_at"),
            "last_company_run_at": None,
            "org_run_time": "07:00",
            "org_weekly_day": 0,
            "host_project_id": hosts[0] if hosts else None,
        }

    async def list_empty(conn, org_id, cid):
        return []

    async def create_run(conn, org_id, project_id, created_by, kind, payload):
        if kind in s.active_runs:
            return None
        s.runs.append((kind, payload))
        return {"id": uuid4(), "kind": kind}

    async def write_audit(conn, org_id, actor_id, entity, entity_id, action, **kw):
        s.audit.append({"entity": entity, "action": action, **kw})

    monkeypatch.setattr(auth, "get_profile", get_profile)
    monkeypatch.setattr(routes, "write_audit", write_audit)
    monkeypatch.setattr(aliases, "write_audit", write_audit)
    monkeypatch.setattr(imports, "write_audits", write_audits)
    monkeypatch.setattr(run_queries, "create_run", create_run)
    monkeypatch.setattr(exclusion_queries, "find_excluded", find_excluded)
    monkeypatch.setattr(project_queries, "get_project", get_project)
    monkeypatch.setattr(project_queries, "list_members", list_members)
    monkeypatch.setattr(exclusion_queries, "is_excluded", is_excluded)
    for fn in (
        find_company_by_domain,
        upsert_company,
        link_project_company,
        get_project_company,
        list_project_companies,
        update_project_company_status,
        get_company,
        update_company_ats,
        add_alias,
        delete_alias,
        list_aliases,
        find_companies_by_domains,
        upsert_companies,
        list_linked_company_ids,
        link_project_companies,
    ):
        monkeypatch.setattr(queries, fn.__name__, fn)
    monkeypatch.setattr(queries, "list_evidence", list_empty)
    monkeypatch.setattr(
        queries, "update_company_refresh_frequency", update_company_refresh_frequency
    )
    monkeypatch.setattr(schedule_queries, "get_company_schedule", get_company_schedule)
    return s


def add_user(store: Store, role: str = "consultant", org_id: UUID = ORG) -> tuple:
    uid = uuid4()
    store.profiles[uid] = {
        "id": uid,
        "org_id": org_id,
        "full_name": "Test User",
        "role": role,
        "org_name": "Demo Search Partners",
    }
    return uid, {"Authorization": f"Bearer {make_token(uid)}"}


def add_project(store: Store, owner: UUID, org_id: UUID = ORG) -> UUID:
    pid = uuid4()
    store.projects[pid] = {"id": pid, "org_id": org_id, "name": "UK fintech"}
    store.members.append({"project_id": pid, "profile_id": owner, "role": "owner"})
    return pid
