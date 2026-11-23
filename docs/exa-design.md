# Exa rebuild design (slices 26a to 26f)

Agreed 21 Nov 2026. Evidence: `docs/spikes/exa.md`. Each slice still gets its own `slices/<id>.md` and plan approval before code; record changes to this design there and move lasting ones into `PLAN.md`.

## Context

The Exa spike (`docs/spikes/exa.md`) showed one Exa Webset beats the current Tavily + OpenAI discovery on the healthtech test: 27 distinct companies vs 19, a 5 of 8 blind pass rate vs 3 of 8, and near-complete fields in one call. It also showed that Webset criteria only check Exa's own company profile, that Exa contradicts itself, and that it sometimes invents funding facts. So Exa replaces Tavily completely, and our own gates (exclusions, dedupe, Companies House, conflict flags, scoring, evidence) stay the source of truth. This design rebuilds discovery, enrichment, signals and search roles on Exa in six slices, each leaving the app runnable.

### What research found that changes the plan

1. **Websets do report cost.** Every saved spike webset has `searches[].costDollars` (v1 $0.259, v2 $0.238, healthtech $1.126 = the $1.12 balance drop). The spec says it is returned once the search finishes, for pay-as-you-go teams, keeps growing until the webset is `idle`, and "is not an invoice record". The spike doc now carries a correction; v1 + v2 reported $0.50 against a $0.24 balance change, so reported figures still need reconciling.
2. **No events API needed.** `GET /v0/websets/{id}/items?sourceId=<search id>` lists one search's items, and the search object carries `progress` (`found`, `analyzed`, `completion`). Polling the search plus its items gives live progress without `/v0/events`.
3. **Duplicate-domain bug cause** (Scarlet x3, Semble x2): the domain is the LLM's guess (`discovery/prompts.py:54`), and `verify` (`discovery/nodes.py:213`) follows redirects but never re-derives the domain from the final URL. Nothing matches by name, though `normalise_name()` exists (`companies/names.py:8`). The system-only `redirect` alias kind exists but nothing writes it.
4. **Keyword bug**: `matches_keywords()` at `discovery/nodes.py:164` is `k.lower() in text`.
5. **Signals and search roles only need `SearchResult(title, url, content, published_date)`**, so they move to Exa by swapping one call each. Exa returns `publishedDate`, so search roles should become `possibly_live` far more often than with Tavily, which returned no dates.
6. **`evaluations[].satisfied`** is `true | false | "unclear"` in the spec but `"yes"` in real responses: the parser accepts both.
7. Exa company profiles carry LinkedIn-derived data (`logoUrl` on `media.licdn.com`, headcount). We never store those as facts; only enrichment facts with a non-blocked reference are saved.

---

## A. Architecture and data flow

### 1. System with Exa

```mermaid
flowchart LR
    FE["Next.js frontend"] -->|"JWT"| API["FastAPI"]
    API -->|"SSE run events"| FE
    API --> DB[("Postgres: runs, run_events, companies, evidence, exa_calls")]
    W["Worker and scheduler"] -->|"claim runs, write events and exa_calls"| DB
    W --> H{"RUN_HANDLERS"}
    H --> DISC["discovery"]
    H --> ENR["enrich"]
    H --> SIG["signals"]
    H --> REF["refresh"]
    H -.-> RES["research (26f)"]
    DISC --> EXW["integrations/exa: websets, imports"]
    ENR --> EXW
    SIG --> EXS["integrations/exa: search"]
    REF --> EXS
    RES -.-> EXA_AG["integrations/exa: agent"]
    EXW --> HTTP["integrations/http request()"]
    EXS --> HTTP
    EXA_AG -.-> HTTP
    HTTP --> EXA[("Exa API")]
    DISC --> GATES["gates: exclusions, site, dedupe, Companies House, conflicts"]
    ENR --> GATES
    GATES --> CH["Companies House"]
    GATES --> SITE["company websites"]
    DISC --> LLM["OpenAI"]
    SIG --> LLM
    REF --> LLM
    REF --> ATS["ATS feeds and careers pages"]
    W -.->|"traces"| PH["Phoenix"]
    API -.->|"traces"| PH
```

### 2. One discovery run

```mermaid
sequenceDiagram
    participant UI as Frontend
    participant API as FastAPI
    participant DB as Postgres
    participant W as Worker
    participant LLM as OpenAI
    participant EXA as Exa
    participant G as Gates (site, CH)
    UI->>API: POST /projects/{id}/runs {kind: discovery}
    API->>DB: insert run (queued)
    W->>DB: claim run, emit "started"
    W->>DB: budget check (month spend + estimate vs caps)
    W->>LLM: compile_plan(criteria): query, up to 5 tagged criteria
    W->>EXA: POST /v0/imports + PUT CSV (exclusions + project companies), reused if hash unchanged
    alt project has no webset
        W->>EXA: POST /v0/websets {search, enrichments, exclude, externalId: project_id}
    else
        W->>EXA: POST /v0/websets/{id}/searches {behavior: append, exclude}
    end
    W->>DB: exa_calls row (search id, dashboard url), projects.exa_webset_id
    loop every EXA_POLL_SECONDS until search completed and webset idle
        W->>EXA: GET search (progress), GET items?sourceId
        W->>DB: emit "Found Acme (acme.com), 12 of 30, 900 analysed"
    end
    W->>DB: exa_calls cost_dollars from costDollars
    loop each item
        W->>W: parse, keyword gate, exclusion gate
        W->>G: homepage fetch (final domain), Companies House
        W->>W: dedupe by final domain and name, conflict flags
    end
    W->>LLM: score_fit in batches of 10 (verdicts, facts, flags)
    W->>DB: upsert companies, link with fit and review_flags, evidence, field_sources
    W->>DB: queue enrich (LinkedIn, company number), emit "done" with stats
    UI->>API: GET /runs/{id}/events (SSE) shows each step live
```

### 3. Enrichment, signals and search roles on Exa

```mermaid
flowchart TD
    subgraph ENRICH["enrich run (26c)"]
        E1["companies with blank fields, not from a webset"] --> E2["Exa import CSV: name, url"]
        E2 --> E3["enrich webset: import + enrichments for wanted fields"]
        E3 --> E4["parse items, drop blocked refs, conflict flags vs stored values"]
        E5["company website: LinkedIn link, printed company number"] --> E6["Companies House: number check, name + address search"]
        E4 --> E7["fill_company_fields, field_sources, evidence"]
        E6 --> E7
    end
    subgraph SIGNALS["signals run (26d)"]
        S1["monitored companies due a check"] --> S2["Exa search: category news, startPublishedDate, excludeDomains"]
        S2 --> S3["anchor to company, ArticleMatches"]
        S3 --> S4["SignalList LLM, quote check"]
        S4 --> S5["company_signals, news evidence, funding cross-check flag"]
    end
    subgraph ROLES["refresh: search roles (26d)"]
        R1["ATS feed or careers page: verified_live"] --> R4["dedupe, score"]
        R2["Exa search: job advert query, last 30 days, ATS hosts excluded"] --> R3["SearchRoleList LLM, quote check; possibly_live or unverified, never verified_live"]
        R3 --> R4
    end
```

### 4. Span tree for a discovery run

```mermaid
flowchart TD
    ROOT["run.discovery (CHAIN) session_id = run_id; output: final stats"] --> P["discovery.plan (CHAIN)"]
    P --> PL["discovery.plan.llm (LLM)"]
    ROOT --> IMP["exa.import.create (TOOL) rows, hash, reused?"]
    ROOT --> WS["exa.webset.create or exa.webset.search (TOOL) ids, query, criteria, count, dashboardUrl"]
    ROOT --> WT["exa.search.wait (TOOL) one span event per poll; output found, analyzed, status, cost"]
    ROOT --> IL["exa.items.list (TOOL) pages, item count"]
    ROOT --> IT["discovery.item (CHAIN) x N; output verdicts, facts, refs, gates, flags, outcome"]
    IT --> HF["homepage.fetch (TOOL)"]
    IT --> CHS["companies_house.* (TOOL)"]
    ROOT --> SC["discovery.score (CHAIN)"]
    SC --> SCL["score_fit.llm (LLM) per batch"]
    ROOT --> SV["discovery.save (CHAIN) saved, flagged, below threshold"]
```

---

## B. Exa integration layer: `backend/app/integrations/exa/`

Plain async functions over `request()` in `app/integrations/http.py` (no `exa_py`). Network only: no database writes; each function returns the Exa body plus parsed cost, and handlers record it.

| Module | Functions |
| --- | --- |
| `client.py` | `exa_request(method, path, span_name, body=None, params=None)`: base URL and `x-api-key` from settings, `EXA_TIMEOUT_SECONDS`, opens the `tool_span`, logs Exa's error body (truncated, never the key) on `HTTPStatusError`, sets a short JSON output (ids, status, counts, `dashboardUrl`, cost). `cost_of(body)` reads `costDollars.total`. |
| `websets.py` | `create_webset`, `create_search`, `get_search`, `cancel_search`, `get_webset`, `list_items(webset_id, source_id)` (cursor paging, `limit=100`, strips `properties.content`), `wait_for_search(webset_id, search_id, on_progress)` (polls `EXA_POLL_SECONDS`, gives up after `EXA_MAX_WAIT_SECONDS` and cancels), `preview(search)` (26e). |
| `imports.py` | `create_csv_import(rows, title, metadata)`: POST `/v0/imports`, PUT the CSV to `uploadUrl` (no API key on that request), poll until `completed` or `failed`. |
| `search.py` | `search(query, *, category=None, start_published=None, exclude_domains=None, num_results=10) -> SearchOutcome(results: list[SearchResult], cost)`. `SearchResult` keeps today's fields (`title`, `url`, `content`, `published_date`) so callers barely change; `content` is the joined `highlights`, capped at 800 chars. |
| `agent.py` (26f) | `create_run`, `get_run`, `stream_events(run_id)`. |
| `shapes.py` | Pydantic shapes for the parts we read (search, item, evaluation, enrichment result, reference), all lenient (`extra="ignore"`). |

Move `trace_url()` (LinkedIn masking) from `integrations/search.py` to `app/tracing.py` so every Exa span uses it.

**Settings** (`app/config.py`): `exa_api_key`, `exa_base_url`, `exa_timeout_seconds` (60), `exa_poll_seconds` (10), `exa_max_wait_seconds` (1800), `exa_discovery_max_count` (50), `exa_scheduled_count` (20), `exa_cost_per_item_estimate` (0.05), `exa_cost_per_search_estimate` (0.01), `exa_run_budget_dollars` (3), `exa_monthly_budget_dollars` (15), `exa_funding_recent_years` (3), `exa_agent_effort` (`medium`, 26f). Removed over the slices: `tavily_api_key`, `discovery_max_rounds`, `discovery_queries_per_round`, `discovery_results_per_query`, `discovery_max_llm_calls` (replaced by a small score-batch cap), `enrich_results_per_query`.

---

## C. Each stage redesigned

### Targeting (26b, preview in 26e)
- `discovery/plan.py`: `compile_plan(criteria)` makes one fast LLM call (`call_llm("discovery_plan", "fast", ExaPlan)`) turning `format_criteria()` into `ExaPlan{query, criteria: [{description, checks}]}`, at most 5 criteria, each tagged `checks` in `hq | sector | funding | size | ownership | other`, so conflict rules know which verdict to compare with which fact. Recency and independence are folded into the funding and ownership criteria, as the spike's v2 did. Validation trims to 5 and requires a non-empty query.
- Enrichments are fixed in code, not LLM-made (`ENRICHMENTS` in `plan.py`): `funding_stage` (options incl. Acquired, Public, Private equity backed), `funding_date`, `employees`, `hq_city`, `hq_country`, `ownership` (options: independent, subsidiary or acquired, private equity backed, public), `careers_url`, `operating_countries`. Each carries `metadata.key`.
- 26e adds `POST /projects/{id}/discovery/preview`: compiles the plan and calls `/v0/websets/preview`, showing the query, criteria and sample companies before spending.

### Discovery (26b): a plain run handler replaces the LangGraph graph (decided)
Exa does the search loop, so the run is a straight line: plain functions called from `handler.py`, each step in a `chain_span`. The `langgraph` dependency goes if nothing else imports it, and the LangGraph line in the project conventions and `PLAN.md` conventions is updated to say LangGraph is not used. Files in `features/companies/discovery/`: `handler.py` (the run), `plan.py`, `items.py` (pure: Exa item to our candidate dict), `gates.py` (pure rules), `scoring.py` (reuses today's `FitScoreList` prompt with verdicts and facts), `save.py`, `prompts.py`, `shapes.py`.

1. **Budget check** (section F). Count = `payload.target` or `target_volume`, then capped by `exa_discovery_max_count`, by the run budget / per-item estimate, and by what is left of the monthly cap. Scheduled runs use `exa_scheduled_count`.
2. **One webset per project**: `projects.exa_webset_id`, created on the first run with `externalId = project_id` and metadata `{org_id, project_id}`. Every later run adds a search with `behavior: append` and per-search criteria, so a criteria edit just changes the next search.
3. **Exclude**: one CSV import per project holding org exclusions (domains, names) plus every company already in the project, identified by URL. Its content hash is stored on the `exa_calls` row; an unchanged hash reuses the import. Passed as `exclude: [{source: import, id}]`. Exa's exclude is a cost saver, not a gate: our gates still run.
4. **Live progress**: `wait_for_search` polls; each poll lists the search's items and emits `Found <name> (<domain>)` for new ones and a counts event (`found`, `analyzed`, `completion`). Items are processed after the search completes and the webset is `idle`, so enrichments are final.
5. **Crash safety**: the search id is written to `exa_calls` as soon as it exists; a rerun of the same run resumes polling that search instead of paying for a new one.
6. **Gates per item**, in order, each outcome recorded on the item's span:
   - parse: domain from `properties.url` via `canonical_domain()`; no valid domain drops it (`invalid_domain`).
   - any verdict `false` drops it (`criterion_failed`); `unclear` adds flag `unclear_<checks>`.
   - keyword exclusion on whole words and phrases (fixes "pharma" vs "pharmacy"): new `keyword_hit(text, keywords)` in `gates.py`, a regex with word boundaries, used here only (role exclusions already work by whole word).
   - exclusions by domain and name (`is_excluded`), alias aware.
   - site must load (`find_site_facts`); the **final domain after redirects** becomes the domain. If it differs, the original is saved as a `redirect` alias, and an existing company on the final domain is reused (fixes Scarlet and Semble).
   - dedupe within the run and project by final domain, then by `normalise_name()`: a same-name company on another domain is not saved again but flagged `possible_duplicate` on the existing link.
   - Companies House: printed number as today; 26c adds the name plus registered-address search.
   - conflict flags (below).
7. **Conflict and review flags** (pure `conflict_flags(item, plan, criteria, today)`). Decided: the company is saved as `new` with a "Needs review" badge, the conflicting field stays blank, and the flag holds both values and their reference URLs. Flags stay as history after approval; the badge shows while the status is `new` or `researching`.
   - `funding_stage_conflict`: funding criterion satisfied but the stage enrichment is outside the project's `funding_stages`, or is Public, Private equity backed or Acquired (Hexarad, Lilli).
   - `funding_date_conflict`: funding criterion satisfied but `funding_date` is older than `exa_funding_recent_years` (iwoca), or in the future.
   - `hq_conflict`: HQ country disagrees across the profile, the `hq_country` enrichment and the project's `locations` (Leanpay, if its enrichment says Slovenia).
   - `size_conflict`: `employees` enrichment vs profile headcount more than 2x apart, or outside `company_sizes`.
   - `ownership_conflict`: ownership enrichment is subsidiary, acquired, PE or public while the ownership criterion passed (Curve).
   - `unsourced_fact` (trace only, not a flag): a fact whose references are all blocked (`BLOCKED_DOMAINS`: LinkedIn, Crunchbase and the other funding databases, people-data sites) or missing is dropped.
8. **Scoring**: smart model in batches of 10, given the brief, name, description, verdicts with reasoning, kept facts and flags; reasons may only link reference URLs we hold (`clean_reasons()` reused). Below `DISCOVERY_MIN_FIT_SCORE` is not saved.
9. **Save**: `upsert_company` (fills blanks only) with name, domain, website, summary (Exa description, 500 chars), hq_location, size_band (banded from `employees` with `enrichment/size.py`), funding_stage, funding_date, operating_geographies, careers_url (only if on the company's domain or a known ATS host); `field_sources` from each fact's first kept reference; one `evidence` row per kept reference (`website` when on the company's domain, otherwise `news`, extract = the enrichment's reasoning, 500 chars). `link_project_company` adds `exa_item_id` and `review_flags`. Then queue `enrich` as today (it only fills LinkedIn and the company number now, since the rest is filled).
10. **Stop reasons**: `completed`, `timeout`, `monthly_budget`, `run_budget`, `no_results`, `canceled`.

### Enrichment and list upload (26c)
- `enrich` keeps its selection rules and site reading (LinkedIn from the site, printed number), and replaces the Tavily own-site and news searches with one **enrich webset per run**: an Exa import of the selected companies (name, URL), a webset created from it with only the enrichments for wanted fields, items matched back by domain. The same `items.py` parsing, blocked-reference rule and `conflict_flags` (against stored values) apply; agreeing facts go through `fill_company_fields` with sources and evidence.
- **Companies House name and address search**: new `search_companies(name)` in `integrations/companies_house.py`. Accept only one active company whose normalised name equals the company's or its printed legal name, and whose registered locality or postcode matches the Exa HQ. No match on a UK-located project adds flag `no_uk_registration_match`. Used by discovery and enrich.
- **Company list upload**: the CSV route stays synchronous, then queues an `enrich` run for the rows it added; that run's import is the "Exa import" for the list. Uploaded companies join the project's exclude import automatically.
- "Fill details" on the company page is the re-enrich on demand (blank fields only, as now).

### Scheduled discovery (26e): our scheduler, weekly by default (decided)
Keep `cron.queue_due` adding a search to the project's webset with `exa_scheduled_count` (20). Exa monitors need a public webhook URL (or polling), fire at most daily on fixed criteria, and would spend outside our budget guard and `SCHEDULES_ENABLED`. Our scheduler keeps one code path, the switch, the Activity page and the cap.

The org default discovery frequency changes from daily to **weekly** (`ORG_DEFAULTS` in `schedules/rules.py` and the `org_settings.discovery_frequency` server default); projects can still choose daily. Existing `org_settings` rows keep what an admin saved. About $0.80 per project per week at 20 companies. This changes a required default (S1.11 says daily), so `coverage.md` S1.11 becomes Partial with the reason, and `roadmap.md` gets an open question: "Discovery now defaults to weekly because each run costs money; is that acceptable?"

### Signals and search roles (26d)
- `signals/gather.news_search` calls `exa.search(f'"{name}"', category="news", start_published=today - 365d on first check else 31d, exclude_domains=BLOCKED_DOMAINS)`. Anchoring, `ArticleMatches`, `SignalList` and quote checks stay. New: a funding signal dated after the company's `funding_date` adds flag `funding_newer_in_news` on its project links (lesson 4).
- `vacancies/sources/search.py` calls `exa.search(query, start_published=today - 30d, exclude_domains=[...BLOCKED, anchors, ATS hosts])`. Statuses unchanged: `possibly_live` when dated within 30 days, else `unverified`, never `verified_live`.
- Exa search monitors are not used: they need webhooks and their own schedules.
- Vacancy refresh from ATS feeds and careers pages is unchanged.

### Deleted
- 26b: `discovery/graph.py`, `state.py`, the `plan_queries`, `route_searches`, `search_one`, `merge_results`, `extract_candidates` nodes and their prompts, discovery's Tavily tests, the four `discovery_*` round settings, and the `langgraph` dependency if nothing else uses it.
- 26c: enrichment's own-site and news Tavily searches and `tavily_own_site.json`, `tavily_funding_news.json` (the `ArticleMatches` helpers move to `signals/` since signals still uses them).
- 26d: `integrations/search.py`, `tavily_api_key`, `tavily_search.json`, `tavily_signals_news.json`, `tavily_job_search.json`, `tests/integrations/test_search.py`, `tavily.com` in `BLOCKED_DOMAINS`, Tavily mentions in `PLAN.md`.

---

## D. Schema changes (Alembic, hand-checked; RLS on every new table in the same migration)

| Slice | Change |
| --- | --- |
| 26a | New `exa_calls`: id, org_id, project_id (nullable), run_id (nullable, FK `runs` on delete set null), kind (`webset`, `webset_search`, `import`, `enrich_webset`, `search`, `agent`), exa_id, status, cost_dollars numeric(10,4) nullable, cost_source (`exa`, `estimate`), units jsonb (items, analyzed, searches, enrichments, import hash), dashboard_url, created_at, finished_at. Index (org_id, created_at), index (run_id). `ENABLE ROW LEVEL SECURITY`. |
| 26b | `projects.exa_webset_id` text nullable unique. `project_companies.exa_item_id` text nullable, `project_companies.review_flags` jsonb not null default `[]` (list of `{code, detail, values, source_urls}`). `evidence.source_type` CHECK unchanged (Exa references map to `website`, `news`). |
| 26e | `org_settings.exa_monthly_budget_dollars` numeric nullable (null = settings default). |
| 26f | New `company_research`: id, org_id, company_id, run_id, summary, facts jsonb, sources jsonb, cost_dollars, created_at; RLS. |

Every query on these filters by `org_id`. Run ids and Exa ids live in `exa_calls` and in run stats, not new `runs` columns.

---

## E. Tracing

- **Fix first (26a)**: `app/tracing.py` imports `langchain_core.runnables` at module level (it is already installed via `langchain-openai`) and wraps `get_current_span()` in a try that falls back to the active OTel span, so spans nest correctly outside LangGraph. Test: a `tool_span` inside a `chain_span` with no graph nests under it.
- **Tool spans, one per Exa call**: `exa.webset.create`, `exa.webset.search`, `exa.webset.get`, `exa.search.wait`, `exa.items.list`, `exa.import.create`, `exa.search`, `exa.agent.run`. Polls are **span events** on `exa.search.wait` (found, analyzed, completion, status), not spans each: about 20 polls per run would bury the tree. That replaces the brief's `exa.events.poll`, since we do not use `/v0/events`.
- **Attributes**: `exa.webset_id`, `exa.search_id`, `exa.import_id`, `exa.status`, `exa.count`, `exa.found`, `exa.analyzed`, `exa.dashboard_url`, `exa.cost_dollars` and `exa.cost_source` once known, `exa.criteria` (the five descriptions), `search.category`, `search.start_published`.
- **Outputs never hold** page text, `properties.content`, contact details or the API key. Reference URLs go through `trace_url()`; snippets are cut to 200 chars.
- **`discovery.item` chain span per item**: attributes `exa.item_id`, `company.domain`; JSON output `{verdicts: [{criterion, checks, satisfied, ref_urls}], facts: {key: {value, ref_urls, kept}}, gates: {keyword, exclusion, site: {loaded, final_domain, redirect_alias}, dedupe, companies_house}, flags: [codes], outcome: "saved" | "dropped:<reason>" | "below_threshold", fit_score}`. Answers "why was this company saved or dropped".
- **Enrich**: `enrich.company` keeps its report and gains `exa: {item_id, facts, kept, conflicts}`.
- **Agent (26f)**: `exa.agent.run` with child `exa.agent.call` spans grouped by `callId` from the run's events stream (query, result count, URLs).
- **Costs**: each Exa span carries its cost; the run's stats get `exa_cost_dollars` and `exa_cost_source`; `exa_calls` rows feed the Activity page.
- **Nesting**: everything sits under `run_trace_context()` with `session_id = run_id`.
- **Debugging a bad discovery run in Phoenix**: open the session by run id; read the root's stats (stop reason, found, dropped counts, flagged); open `exa.webset.search` for the compiled query and criteria and follow `exa.dashboard_url` into Exa; filter `discovery.item` spans by `outcome` to see each drop reason and its gate; read `discovery.plan.llm` if the criteria look wrong and `score_fit.llm` if good companies scored low.

---

## F. Cost controls

- **Per run**: the count is the lever, since cost is only known at the end. Count is capped so `count x exa_cost_per_item_estimate <= exa_run_budget_dollars` ($3 default, about 60 companies). Search-based runs (signals, search roles) stop when their running cost passes `exa_run_budget_dollars`.
- **Per org per month**: spend = sum of `exa_calls.cost_dollars` this calendar month (UK time), counting estimates for calls with no reported cost. A run whose estimate would pass the cap does not call Exa: it finishes `done` with `stop_reason: monthly_budget` and the event "Exa monthly budget reached ($14.20 of $15)". Scheduled runs do the same, and count as their slot's run, so they are not re-queued straight away.
- **Reported vs estimated**: when `costDollars` is missing (other plans, or a crash), the row stores the estimate with `cost_source: estimate`. Reported costs larger than 1.5x the estimate log a WARNING so the estimate gets tuned.
- **UI (26e)**: Activity page "Exa spend" card: this month vs cap, by kind and project, the last 10 calls with Exa dashboard links, and a note that Exa's figures are estimates and billing lags by hours, so check the Exa dashboard. Settings: admins set the monthly cap. Run logs show `exa_cost_dollars` with the other stats (no frontend change needed; stats render generically).

---

## G. Testing

- **Fixtures** in `backend/tests/fixtures/`, built from the saved spike responses and the spec, sanitised (no `properties.content`, no logo URLs, no people): `exa_webset_created.json`, `exa_search_running.json`, `exa_search_completed.json` (with `costDollars`), `exa_items_page1.json` and `exa_items_page2.json` (cursor paging), `exa_import_created.json`, `exa_import_completed.json`, `exa_search_news.json`, `exa_search_jobs.json`, `exa_error_400.json`, `exa_agent_run.json` (26f).
- The items fixtures hold one case per lesson: an iwoca-style date conflict, a Hexarad-style PE stage, a Leanpay-style HQ conflict, a future funding date, a Scarlet-style redirect duplicate, an Evaro-style "pharmacy" description against the "pharma" keyword, an `unclear` verdict, and a fact citing only blocked sources.
- **Mocking**: the existing `mock_http` fixture (`tests/conftest.py:77`, `httpx.MockTransport`) with a small path router; `api_keys` in `tests/integrations/conftest.py` gains `exa_api_key`. No respx. LLM via `fake_llm.py`.
- **Tests**: integration (`tests/integrations/exa/`: headers, bodies, paging, wait timeout and cancel, import upload, cost parsing, error logging without the key, span attributes and masking); pure gates (`keyword_hit`, `conflict_flags`, dedupe by final domain and name, blocked references); the discovery handler end to end on fixtures (stats, stop reasons, budget stop, resume after crash, review flags saved, redirect alias written); tracing (nesting outside a graph, `discovery.item` output); migrations upgrade and downgrade; frontend tests for the review badge and spend card.

---

## H. Slices

Ids 26a to 26f (25b is the latest used; Group C uses 19, 20, 20b). Each gets `docs/slices/<id>.md` and its own plan approval before code.

| # | Branch | Scope | Closes | App after it |
| --- | --- | --- | --- | --- |
| 26a | `slice/26a-exa-foundation` | `integrations/exa/` (client, websets, imports, search, shapes), settings, `exa_calls` table and queries, tracing fix and `trace_url` move, fixtures, tests; one cheap live check (count 3) that an `append` search skips items already in the webset and that `exclude` honours an import | Groundwork | Unchanged for users |
| 26b | `slice/26b-exa-discovery` | Discovery on Websets: plan, one webset per project, exclude import, live progress, gates (whole-word keywords, final-domain dedupe with redirect aliases, name duplicates), conflict flags, scoring, save with sources and review flags; per-run and monthly caps from settings; review badge and filter in the companies table; LangGraph graph deleted | S2.01, S2.04, S2.05, S2.09 (rebuilt); fixes the duplicate and keyword bugs | Discovery on Exa; enrich, signals, roles still on Tavily |
| 26c | `slice/26c-exa-enrichment` | Enrich run on an Exa import and enrich webset; Companies House name and address search; list upload queues enrichment; Tavily removed from enrichment | S1.17, S2.01, S2.03, S2.06 (rebuilt) | Enrichment on Exa |
| 26d | `slice/26d-exa-search` | Signals and search roles on Exa search; funding cross-check flag; Tavily code, settings and fixtures removed | S2.06, S3.05, S3.06 (rebuilt) | No Tavily left |
| 26e | `slice/26e-exa-schedules-cost` | Scheduled discovery as appended searches of 20; org default discovery weekly; org monthly cap in Settings; Activity "Exa spend" card; targeting preview | S1.11 (now Partial: weekly default), S2.11 (rebuilt) | Spend visible and capped per org |
| 26f | `slice/26f-exa-research` (optional) | "Research this company" on the company page: an Exa Agent run, events as child spans, results saved as research notes with sources, never as facts without our checks | | Optional |

Docs: each slice adds its row to `PLAN.md` section 8 when it starts and updates `coverage.md` when it merges, as `docs/README.md` says.

---

## I. Verification

- **Every slice**: `uv run pytest`, `uv run ruff check . && uv run ruff format .`, `uv run alembic upgrade head` then downgrade one and back; frontend `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm build`, `pnpm gen:api` after API changes. Stop any API or worker I start; leave Phoenix and `pnpm dev` running.
- **26b live check**: clone both baseline projects ("Slice 07 test: UK fintech scale-ups", "Spike 2: UK healthtech scale-ups"; originals untouched), run discovery on each clone at target 30, and compare against the stored Tavily companies with a ported `compare.py` (overlap, field fill, sources per company, Companies House match, flagged count, distinct companies), plus a blind check of 8 random companies per side, as the spike did. Expect no duplicate domains and no "pharmacy" exclusion. Note the Exa balance before and after and compare with `exa_calls`.
- **26c**: upload the fintech baseline's companies as a CSV into a fresh project, run enrich, compare field fill and conflicts with the baseline's Tavily values.
- **26d**: run signals and a refresh on a monitored project; compare signal counts and the `possibly_live` vs `unverified` split with the Tavily-era data.
- **Phoenix**: for one run, confirm a saved and a dropped company each explain themselves from their `discovery.item` span.

---

## J. Risks and open questions

- **Spend at scale**: about $0.04 per enriched company measured. Weekly scheduled discovery at 20 companies is about $3.20 a month per project; a project set to daily is about $24. The $15 monthly cap stops it; the client is asked whether weekly is acceptable.
- **One Websets operation at a time** (26a live check: `maxConcurrent` 1, `maxQueued` 50): several projects' discovery runs queue at Exa, so waits must allow for queueing and schedules should be spread out.
- **Free tier**: $18.28 balance and no payment method; `costDollars` is only promised on pay-as-you-go plans, so estimates must work alone. Concurrency limits from `GET /v0/teams/me` are checked in 26a.
- **Reported cost is "not an invoice record"**: v1 + v2 reported $0.50 against a $0.24 balance drop; healthtech matched. Reconcile monthly against the Exa dashboard; billing lags by hours.
- **Webset semantics to confirm in 26a**: whether an `append` search skips items already in the webset, and import upload and processing time. If `append` repeats items, the exclude import already lists the project's companies.
- **Data quality** outside UK fintech and healthtech is untested; Exa profiles lean on LinkedIn-derived data, which we never save as facts.
- **No fallback** once Tavily is gone: an Exa outage stops discovery, signals and search roles (ATS refresh still works).
- **Criteria compile drift**: the LLM-made criteria change between runs; stored in stats and traces so they can be compared, and the 26e preview shows them before spending.
