"""Exa Websets in demo replay mode: searches over the fictional companies.

Discovery runs unchanged against these answers: imports, the project's webset,
a search that "finds" companies over a few polls, its items with criteria
verdicts and enrichments, cancel and preview. Matching is plain rules over
data.json: the query's sector words pick a sector group, and a criterion on
headquarters, funding stage or headcount drops companies that fail it, as
Exa's own checks would. State lives in this process, which is enough for the
one replay worker; the webset id comes from the project id, so a restarted
worker can still append to it.
"""

import csv
import io
import json
import re
from itertools import zip_longest
from typing import Any

import httpx

from app.features.companies.discovery.plan import enrichment_specs
from app.features.demo.sites import funding_date, headcount

WEBSETS = "/websets/v0"
UPLOAD_HOST = "demo-upload.example"
NO_COST = {"total": 0.0}
# Polls a search takes to finish, so progress shows found counts growing.
SEARCH_POLLS = 3
SECTOR_GROUPS = {
    "fintech": ("fintech", "payments", "lending", "insurtech"),
    "health": ("digital health", "diagnostics", "healthtech"),
    "climate": ("climate tech", "energy", "clean tech"),
}
# Words in a query or criterion that point at each group. "finance" is left
# out: projects hiring finance leaders say it whatever their sector.
GROUP_WORDS = {
    "fintech": (
        "fintech",
        "payments?",
        "lending",
        "lenders?",
        "banking",
        "insurtech",
        "wealth",
        "investing",
        "savings",
        "credit",
    ),
    "health": (
        "health",
        "healthtech",
        "healthcare",
        "medtech",
        "diagnostics?",
        "clinical",
        "clinics?",
        "care",
        "medical",
    ),
    "climate": (
        "climate",
        "energy",
        "clean",
        "cleantech",
        "carbon",
        "batter(y|ies)",
        "solar",
        "grid",
        "heat",
        "renewables?",
        "net zero",
        "ev",
    ),
}
STAGE_RE = re.compile(r"\b(seed|series [a-e])\b", re.I)
NUMBER_RE = re.compile(r"\d[\d,]*")

state: dict[str, dict[str, Any]] = {"websets": {}, "imports": {}}


def reset() -> None:
    # Tests start from empty state.
    state["websets"].clear()
    state["imports"].clear()


def respond(status: int, body: Any) -> httpx.Response:
    return httpx.Response(
        status, text=json.dumps(body), headers={"content-type": "application/json"}
    )


def group_of(c: dict[str, Any]) -> str | None:
    sector = (c.get("sector") or "").lower()
    return next((g for g, names in SECTOR_GROUPS.items() if sector in names), None)


def groups_in(text: str) -> set[str]:
    lowered = text.lower()
    found = {
        group
        for group, words in GROUP_WORDS.items()
        if any(re.search(rf"\b{w}\b", lowered) for w in words)
    }
    return found or set(GROUP_WORDS)


def passes(c: dict[str, Any], criterion: str) -> bool:
    # What Exa's check of this criterion would say about the company.
    text = criterion.lower()
    if "headquarter" in text and ("united kingdom" in text or " uk" in text):
        return c["hq_location"].endswith("United Kingdom")
    stages = {s.lower() for s in STAGE_RE.findall(text)}
    if "funding" in text and stages:
        return (c.get("funding_stage") or "").lower() in stages
    if "employees" in text:
        numbers = [int(n.replace(",", "")) for n in NUMBER_RE.findall(text)]
        n = headcount(c)
        if len(numbers) >= 2 and n is not None:
            return numbers[0] <= n <= numbers[1]
    return True


def candidates(companies: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    # Companies in the query's sector groups, discover-only and seeded ones
    # taking turns, so a run finds a mix of both.
    groups = groups_in(query)
    fitting = [c for c in companies if group_of(c) in groups]
    seeded = [c for c in fitting if "links" in c]
    found_only = [c for c in fitting if "links" not in c]
    mixed = [c for pair in zip_longest(found_only, seeded) for c in pair if c]
    return mixed


def about_ref(c: dict[str, Any], path: str = "/about") -> list[dict[str, str]]:
    return [{"url": f"https://{c['domain']}{path}", "title": c["name"]}]


def evaluation(c: dict[str, Any], criterion: str) -> dict[str, Any]:
    return {
        "criterion": criterion,
        "satisfied": "yes",
        "reasoning": f"{c['name']}'s own site supports this: {c['summary']}",
        "references": about_ref(c),
    }


def enrichment_values(c: dict[str, Any]) -> dict[str, tuple[list[str], str]]:
    # Our enrichment key -> (Exa's result strings, the page it cites). A
    # company's replay_conflict replaces values, so Exa can contradict itself.
    city, _, country = c["hq_location"].partition(", ")
    stage = c.get("funding_stage") or ""
    pe = stage.startswith("Private equity")
    owned = "Private equity backed" if pe else "Independent"
    n = headcount(c)
    values: dict[str, tuple[list[str], str]] = {
        "funding_stage": ([stage], "/about"),
        "funding_date": ([funding_date(c).date().isoformat()], "/about"),
        "employees": ([str(n)] if n else [], "/about"),
        "hq_city": ([city], "/about"),
        "hq_country": ([country], "/about"),
        "ownership": ([owned], "/about"),
        "careers_url": ([f"https://{c['domain']}/careers"], "/careers"),
        "operating_countries": ([", ".join(c.get("geographies") or [])], "/about"),
    }
    for key, value in (c.get("replay_conflict") or {}).items():
        values[key] = ([value], values[key][1])
    return values


def item(
    c: dict[str, Any],
    item_id: str,
    source_id: str,
    criteria: list[str],
    enrichments: list[dict[str, Any]],
) -> dict[str, Any]:
    city, _, country = c["hq_location"].partition(", ")
    values = enrichment_values(c)
    results = []
    for e in enrichments:
        key = (e.get("metadata") or {}).get("key", "")
        result, path = values.get(key, ([], "/about"))
        results.append(
            {
                "enrichmentId": e["id"],
                "status": "completed",
                "format": e.get("format"),
                "result": result or None,
                "reasoning": f"Stated on {c['name']}'s own website.",
                "references": about_ref(c, path),
            }
        )
    return {
        "id": item_id,
        "object": "webset_item",
        "source": "search",
        "sourceId": source_id,
        "properties": {
            "type": "company",
            "url": f"https://{c['domain']}/",
            "description": c["summary"],
            "company": {
                "name": c["name"],
                "about": c["summary"],
                "industry": c["sector"],
                "employees": headcount(c),
                "location": c["hq_location"],
                "headquarters": {"city": city, "country": country},
            },
        },
        "evaluations": [evaluation(c, text) for text in criteria],
        "enrichments": results,
    }


def public(obj: dict[str, Any]) -> dict[str, Any]:
    # Without our private keys (those starting "_").
    return {k: v for k, v in obj.items() if not k.startswith("_")}


def advance(search: dict[str, Any]) -> None:
    # One poll's worth of progress: found grows to the full list over
    # SEARCH_POLLS polls, then the search completes at no cost.
    if search["status"] in ("completed", "canceled"):
        return
    search["_polls"] += 1
    total = len(search["_items"])
    step = min(search["_polls"], SEARCH_POLLS)
    found = total * (step - 1) // (SEARCH_POLLS - 1)
    search["status"] = "running"
    search["progress"] = {
        "found": found,
        "analyzed": search["_pool"] * step // SEARCH_POLLS,
        "completion": 100 * step // SEARCH_POLLS,
    }
    if step == SEARCH_POLLS:
        search["status"] = "completed"
        search["costDollars"] = NO_COST


def new_search(webset: dict[str, Any], body: dict[str, Any], companies) -> dict:
    n = len(webset["searches"]) + 1
    enrichments = webset["enrichments"]
    search_id = f"{webset['id']}-search-{n}"
    criteria = [c["description"] for c in body.get("criteria") or []]
    excluded = set()
    for source in body.get("exclude") or []:
        excluded |= state["imports"].get(source.get("id"), {}).get("_domains", set())
    # A later search never returns what an earlier one found (append).
    excluded |= {
        i["properties"]["url"] for s in webset["searches"] for i in s["_items"]
    }
    pool = candidates(companies, body.get("query", ""))
    kept = [
        c
        for c in pool
        if f"https://{c['domain']}/" not in excluded
        and f"https://{c['domain']}" not in excluded
        and all(passes(c, text) for text in criteria)
    ][: body.get("count", 10)]
    search = {
        "id": search_id,
        "object": "webset_search",
        "status": "created",
        "query": body.get("query"),
        "count": body.get("count"),
        "criteria": [{"description": t} for t in criteria],
        "progress": {"found": 0, "analyzed": 0, "completion": 0},
        "_polls": 0,
        "_pool": len(companies),
        "_items": [
            item(c, f"{search_id}-{c['key']}", search_id, criteria, enrichments)
            for c in kept
        ],
    }
    webset["searches"].append(search)
    return search


def imported_items(webset: dict[str, Any], import_ids: list[str], companies) -> list:
    # A webset built from an import (enrichment of manual adds): one item per
    # imported company we know, already enriched.
    by_domain = {c["domain"]: c for c in companies}
    domains = set()
    for import_id in import_ids:
        domains |= state["imports"].get(import_id, {}).get("_domains", set())
    found = [
        by_domain[d]
        for d in sorted(by_domain)
        if f"https://{d}" in domains or f"https://{d}/" in domains
    ]
    return [
        item(c, f"{webset['id']}-{c['key']}", import_ids[0], [], webset["enrichments"])
        | {"source": "import"}
        for c in found
    ]


def create_webset(body: dict[str, Any], companies) -> httpx.Response:
    external = body.get("externalId") or ""
    webset_id = f"demo-ws-{external}"
    if webset_id in state["websets"]:
        return respond(409, {"error": "A webset with this externalId exists"})
    enrichments = [
        {**spec, "id": f"{webset_id}-enr-{n}", "object": "webset_enrichment"}
        for n, spec in enumerate(body.get("enrichments") or [])
    ]
    webset = {
        "id": webset_id,
        "object": "webset",
        "status": "running",
        "externalId": external,
        "enrichments": enrichments,
        "searches": [],
        "_imported": [],
    }
    state["websets"][webset_id] = webset
    if body.get("search"):
        new_search(webset, body["search"], companies)
    import_ids = [i["id"] for i in body.get("import") or [] if i.get("id")]
    if import_ids:
        webset["_imported"] = imported_items(webset, import_ids, companies)
        webset["status"] = "idle"
    return respond(201, view(webset))


def view(webset: dict[str, Any]) -> dict[str, Any]:
    return public(webset) | {"searches": [public(s) for s in webset["searches"]]}


def find_webset(webset_id: str) -> dict[str, Any] | None:
    # By id, or by externalId as Exa allows.
    found = state["websets"].get(webset_id) or state["websets"].get(
        f"demo-ws-{webset_id}"
    )
    if found is None and webset_id.startswith("demo-ws-"):
        # A worker restart lost the state: start an empty webset again.
        found = {
            "id": webset_id,
            "object": "webset",
            "status": "idle",
            "externalId": webset_id.removeprefix("demo-ws-"),
            "enrichments": [
                {**spec, "id": f"{webset_id}-enr-{n}", "object": "webset_enrichment"}
                for n, spec in enumerate(enrichment_specs())
            ],
            "searches": [],
            "_imported": [],
        }
        state["websets"][webset_id] = found
    return found


def get_webset(webset: dict[str, Any]) -> httpx.Response:
    for search in webset["searches"]:
        advance(search)
    if webset["searches"]:
        done = all(s["status"] in ("completed", "canceled") for s in webset["searches"])
        webset["status"] = "idle" if done else "running"
    return respond(200, view(webset))


def list_items(webset: dict[str, Any], params: httpx.QueryParams) -> httpx.Response:
    source = params.get("sourceId")
    items = list(webset["_imported"])
    for search in webset["searches"]:
        if source and search["id"] != source:
            continue
        found = (search.get("progress") or {}).get("found", 0)
        items += search["_items"][:found]
    return respond(200, {"data": items, "hasMore": False, "nextCursor": None})


def preview(body: dict[str, Any], companies) -> httpx.Response:
    # Samples for the query alone, as Exa's preview takes no criteria.
    search = body.get("search") or {}
    query = search.get("query", "")
    groups = groups_in(query)
    found = candidates(companies, query)[: search.get("count", 10)]
    exa_criteria = [
        {"description": f"Company is in {', '.join(SECTOR_GROUPS[g])}"}
        for g in sorted(groups)
    ]
    if re.search(r"\b(uk|united kingdom)\b", query.lower()):
        exa_criteria.append({"description": "Company is based in the United Kingdom"})
    return respond(
        200,
        {
            "search": {"query": query, "criteria": exa_criteria},
            "items": [item(c, f"preview-{c['key']}", "preview", [], []) for c in found],
        },
    )


def create_import(body: dict[str, Any]) -> httpx.Response:
    import_id = f"demo-import-{len(state['imports']) + 1}"
    imported = {
        "id": import_id,
        "object": "import",
        "status": "completed",
        "count": body.get("count", 0),
        "uploadUrl": f"https://{UPLOAD_HOST}/{import_id}",
        "_domains": set(),
    }
    state["imports"][import_id] = imported
    return respond(201, public(imported))


def upload(request: httpx.Request) -> httpx.Response:
    # The CSV for an import: its url column says which companies it holds.
    import_id = request.url.path.strip("/")
    imported = state["imports"].get(import_id)
    if imported is None:
        return respond(404, {"error": "unknown upload"})
    rows = list(csv.reader(io.StringIO(request.content.decode())))[1:]
    imported["_domains"] = {row[1].rstrip("/") for row in rows if len(row) > 1}
    imported["_domains"] |= {d + "/" for d in imported["_domains"]}
    return httpx.Response(200)


def handle(request: httpx.Request, companies: list[dict[str, Any]]) -> httpx.Response:
    # Every request under /websets/v0; unknown paths are a 404.
    path = request.url.path.removeprefix(WEBSETS)
    body = json.loads(request.content or b"{}")
    method = request.method
    if method == "POST" and path == "/websets/preview":
        return preview(body, companies)
    if method == "POST" and path == "/imports":
        return create_import(body)
    if method == "GET" and path.startswith("/imports/"):
        imported = state["imports"].get(path.rsplit("/", 1)[1])
        return respond(200, public(imported)) if imported else respond(404, {})
    if method == "POST" and path == "/websets":
        return create_webset(body, companies)
    parts = path.strip("/").split("/")
    if len(parts) < 2 or parts[0] != "websets":
        return respond(404, {"error": "not recorded in demo mode"})
    webset = find_webset(parts[1])
    if webset is None:
        return respond(404, {"error": "webset not found"})
    if method == "GET" and len(parts) == 2:
        return get_webset(webset)
    if method == "GET" and parts[2:] == ["items"]:
        return list_items(webset, request.url.params)
    if method == "POST" and parts[2:] == ["searches"]:
        search = new_search(webset, body, companies)
        webset["status"] = "running"
        return respond(201, public(search))
    if method == "POST" and len(parts) == 5 and parts[4] == "cancel":
        search = next((s for s in webset["searches"] if s["id"] == parts[3]), None)
        if search is None:
            return respond(404, {})
        search["status"] = "canceled"
        search["costDollars"] = NO_COST
        return respond(200, public(search))
    return respond(404, {"error": "not recorded in demo mode"})
