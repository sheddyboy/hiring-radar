# Hiring Radar: plan

## 1. Goal and scope

Hiring Radar is an AI business development system for an executive search firm: it finds the right companies and their live hiring demand, so consultants can win new search assignments. The usual alternative is asking ChatGPT to search the web for leads.

This MVP covers stages 1 to 3 of the product plan:

1. **Project targeting:** consultants create a BD project describing the market to research.
2. **Company discovery:** the AI builds a verified, deduplicated, scored list of matching companies with evidence.
3. **Live vacancy monitoring:** the system finds relevant open roles at those companies, confirms they are live from the original source, scores them and refreshes daily.

Out of scope until later releases: hiring manager identification, Lusha enrichment, outreach drafting, approval queue, Outlook sending, follow-ups, reply handling, Teams notes, proposals, e-signature. Also out for now: LinkedIn Jobs, Workday sites, Crunchbase.

**What beats ChatGPT:** it knows the project criteria, remembers every company already found, excludes existing clients, verifies sources, confirms roles are live from the employer or ATS, explains every score, and keeps monitoring daily.

### Success criteria
- At least 70% of top-scored companies rated good targets by consultants.
- At least 90% of 'verified live' roles actually live on spot checks.
- New roles at monitored companies appear within a day.
- Consultants prefer it to their ChatGPT routine on their own good-lead examples.

## 2. Key decisions

| Decision | Choice | Why |
| --- | --- | --- |
| Database | Supabase Postgres, London region | Managed, backups, dashboard, Auth included |
| Data access | Frontend talks only to FastAPI | All logic in Python, one security boundary |
| Auth | Supabase Auth with Microsoft (Azure) provider | Consultants use work accounts; Outlook-ready later |
| ORM | SQLAlchemy 2.0 async Core, no ORM classes | Fits no-OOP style, Alembic still autogenerates |
| Migrations | Alembic | Schema as reviewed code |
| Job queue | `runs` table with `FOR UPDATE SKIP LOCKED` | No Redis needed for MVP, status visible in DB |
| Streaming | Worker writes `run_events`, API streams via SSE | Live progress without coupling API to worker |
| LLM | OpenAI via `langchain-openai` (`ChatOpenAI`) | Structured outputs and a mature SDK; traced by the LangChain instrumentation |
| Search | Exa: Websets for discovery and enrichment, Search for news and search roles, behind `integrations/exa/` (replaced Tavily in slices 26a to 26d, see `exa-design.md`) | Better coverage and filled fields than Tavily in the Nov 2026 spike; our gates stay the source of truth, since Webset criteria only check Exa's own profile |
| Vacancy sources | Greenhouse, Lever, Ashby feeds, careers pages | Original employer data, reliable live status |
| Tracing | Arize Phoenix, self-hosted, via OpenTelemetry | Every LLM call, search and graph step traced; keeps CV and contact data inside our environment later |

## 3. Architecture

```mermaid
flowchart TD
    FE["Next.js frontend"] -->|"Sign in with Microsoft"| SA["Supabase Auth"]
    FE -->|"JWT"| API["FastAPI"]
    API --> DB[("Supabase Postgres")]
    W["Worker"] -->|"claim runs, write run_events"| DB
    CRON["Cron"] -->|"enqueue due discovery and refresh runs"| DB
    API -->|"SSE run events"| FE
    W --> DISC["Discovery"]
    W --> MON["Vacancy refresh"]
    DISC --> EXA["Exa Websets"]
    DISC --> CH["Companies House"]
    DISC --> LLM["OpenAI API"]
    MON --> ATS["ATS feeds and careers pages"]
    MON --> LLM
    W -->|"traces"| PHX["Arize Phoenix"]
    API -->|"traces"| PHX
```

Two long-running processes from one codebase: API and worker. The worker also queues scheduled runs; `app.cron` is a manual one-off of the same check.

## 4. Folder structure

The existing `backend/main.py` moves into `backend/app/main.py` in slice 00.

```
.
├── README.md
├── docs/
│   └── plan.md
├── frontend/                          Next.js (slice 11)
│   └── src/
│       ├── app/                       login, auth/callback, (app)/ signed-in pages: projects, companies/[id], exclusions
│       ├── lib/                       supabase.ts, api.ts, api-types.ts (generated), query.tsx, auth.tsx
│       ├── features/<feature>/        api.ts hooks plus components: projects/, companies/, runs/ (sse.ts reads run events), vacancies/, exclusions/
│       └── components/ui/             shadcn components
└── backend/
    ├── README.md
    ├── pyproject.toml
    ├── alembic.ini
    ├── migrations/
    ├── .env.example
    ├── app/
    │   ├── main.py                    create app, setup logging, include routers
    │   ├── routers.py                 single list of feature routers
    │   ├── config.py                  Settings (pydantic-settings), get_settings()
    │   ├── db.py                      async engine, metadata, get_conn
    │   ├── auth.py                    verify Supabase JWT, current user and org
    │   ├── logging.py                 setup_logging(), request id middleware, log context
    │   ├── tracing.py                 setup_tracing(), run_trace_context(), tool_span()
    │   ├── audit.py                   write_audit(), write_audits() for bulk actions
    │   ├── streaming.py               emit_event(), SSE formatting
    │   ├── worker.py                  claim runs, RUN_HANDLERS
    │   ├── cron.py                    queue_due: enqueue due discovery and refresh runs
    │   ├── integrations/
    │   │   ├── llm.py                 get_llm(kind), OpenAI models from settings
    │   │   ├── search.py
    │   │   ├── companies_house.py
    │   │   └── http.py
    │   └── features/
    │       ├── accounts/              organisations, profiles
    │       ├── projects/
    │       ├── exclusions/
    │       ├── templates/             org-wide saved targeting criteria
    │       ├── runs/
    │       ├── companies/
    │       │   ├── domains.py
    │       │   └── discovery/         handler.py, plan.py, exa_search.py, items.py, gates.py, checks.py, scoring.py, save.py, budget.py
    │       └── vacancies/
    │           ├── refresh.py
    │           ├── matching.py
    │           └── sources/           __init__.py (SOURCES), detect.py, greenhouse.py, lever.py, ashby.py, careers_page.py
    └── tests/
        ├── fixtures/
        └── features/
```

Each feature folder holds `tables.py`, `schemas.py`, `queries.py`, `routes.py`, plus feature-specific modules.

Extension points:
- New feature: new folder plus one line in `routers.py`.
- New job source: one file exposing `async def fetch_jobs(board: str) -> list[dict]`, registered in `SOURCES`.
- New background job: one handler function registered in `RUN_HANDLERS`.

## 5. Conventions

### Pydantic
- v2 models are data shapes only: API schemas, settings, LLM structured outputs.
- Per-feature schemas named by purpose: `ProjectCreate`, `ProjectUpdate`, `ProjectOut`.
- Project criteria is a `ProjectCriteria` model stored as JSONB: description (required), then lists defaulting to empty: sectors, locations (country level), regions (cities or regions), workplace_models (`onsite`, `hybrid`, `remote`), company_sizes, funding_stages, revenue_ranges, ownership (`founder_owned`, `vc_backed`, `pe_backed`, `public`, `subsidiary`), growth_signals, competitors, target_roles (with synonyms), exclude_role_keywords, seniority_levels, keywords, exclude_keywords, example_companies. New fields always default to empty, so stored criteria validate without a data migration. `format_criteria()` (`projects/criteria.py`) turns them into prompt text for discovery and scoring; revenue, ownership and growth are weighed by the LLM on evidence, never as hard filters.
- LLM structured output: `llm.with_structured_output(Model).invoke(messages)`.

### LLM (OpenAI)
- OpenAI is the LLM provider. Use `ChatOpenAI` from `langchain-openai`, created only in `integrations/llm.py` via `get_llm(kind)`.
- Two model settings, never hardcoded: `OPENAI_MODEL_FAST` (query planning, extraction, rule-adjacent checks) and `OPENAI_MODEL_SMART` (fit and relevance scoring). Chosen in slice 05 (Nov 2026): `gpt-5.6-luna` for fast and `gpt-5.6-sol` for smart.
- Set temperature low for extraction and scoring, and a request timeout and retry limit on every client. gpt-5 family reasoning models only accept the default temperature (langchain-openai drops other values), so consistency there comes from structured outputs and clear prompts.
- Structured outputs with Pydantic models for every call whose result is stored.
- Search goes through our own integration (`integrations/exa/`; Tavily until slice 26d), not OpenAI's built-in web search, so results can be verified and the provider swapped.
- Use the OpenAI API under business terms (API data is not used for training by default). Check data residency options before real personal data arrives in later releases.
- Track token usage per run in `runs.stats` so cost per project is visible.
- Validate at the edges: API input, LLM output, external API responses.

### SQLAlchemy 2.0
- `Table()` definitions on a shared `metadata` in `db.py`.
- Query functions are async, take `conn: AsyncConnection` first, return dicts or Pydantic models.
- `get_conn` dependency opens a transaction with `engine.begin()`.
- Statuses are text with CHECK constraints.
- Companies and vacancies use upserts so reruns never duplicate.
- Alembic autogenerates; every migration is read and corrected by hand.

```python
async def get_project(
    conn: AsyncConnection, org_id: UUID, project_id: UUID
) -> dict | None:
    stmt = select(projects).where(
        projects.c.org_id == org_id, projects.c.id == project_id
    )
    row = (await conn.execute(stmt)).mappings().first()
    return dict(row) if row else None
```

### Logging
- Stdlib logging configured once in `app/logging.py`. JSON to stdout in production, readable text locally.
- Context via contextvars: request_id, org_id, project_id, run_id on every line.
- Request id middleware sets and returns `X-Request-ID`.
- INFO for run start, finish and counts; WARNING for retries and skips; ERROR with exc_info for failures.
- Never log secrets, tokens, full page contents or personal contact details. LLM prompts and responses go to Phoenix traces, not logs.
- Include run_id in log context so logs and Phoenix traces can be matched.

### Tracing (Arize Phoenix)
Logs answer "what happened in the app". Phoenix traces answer "what did the AI do and why": every LLM call, prompt, response, token count, cost, latency and graph step.

- Packages: `arize-phoenix-otel` and `openinference-instrumentation-langchain`. Because every LLM call goes through `ChatOpenAI`, the LangChain instrumentation already captures OpenAI calls, prompts, responses and token counts, and covers LangGraph. Do not also add `openinference-instrumentation-openai` unless the OpenAI SDK is called directly, or calls are traced twice.
- `app/tracing.py` exposes `setup_tracing()`, called once at startup in both `main.py` (API) and `worker.py`. It calls `phoenix.otel.register(project_name=..., endpoint=..., auto_instrument=True)`. FastAPI's own request tracing is turned off (`FastAPI(telemetry={"tracing": False})`), so the project holds runs and LLM work, not HTTP requests.
- Config from settings: `PHOENIX_ENABLED`, `PHOENIX_COLLECTOR_ENDPOINT`, `PHOENIX_PROJECT_NAME` (`hiring-radar-dev`, `hiring-radar-prod`), `PHOENIX_API_KEY` when auth is on.
- Tracing is off in tests (`PHOENIX_ENABLED=false`) and never blocks the app: if Phoenix is down, the app keeps working and logs a warning.
- One trace per run: the worker wraps each run handler in `run_trace_context(run)`. It opens a `run.<kind>` root span (final stats as output, ERROR status when the run fails) and uses OpenInference `using_attributes` to set session_id = run_id and metadata with project_id and org_id. Log lines and traces then share run_id, so a failed run can be followed from logs into Phoenix.
- Search and integration calls (Exa, Companies House, ATS fetches) use `tool_span()` with the query or source as input and `set_result_count()` as output, never full page contents. Short labels and URLs are fine as output: `exa.search` lists result URLs and dates (LinkedIn URLs other than company pages are masked, since `/in/` URLs name people) and records category, start date, excluded-domain count and cost as attributes; `companies_house.company` says the accounts type; `homepage.fetch` gives the final URL. Tool spans that make a decision use `set_tool_result(span, count, details)` so the output says why: `ats.detect` lists boards and `via` (`redirect`, `html`, `load_failed`), and with no board, `unsupported`: hiring platforms the page loads or links that refresh cannot read yet (Teamtailor, Workable, Personio, Workday and similar, by host; trace only, never a source); `ats.check` gives `reason` (`ok`, `missing`, `no_site_listed`, `site_mismatch`) with the board's site and where it and the company's domain land; `ats.probe` lists slugs, each provider/slug tried and `timed_out`; `ats.careers_page` gives the final URL and JSON-LD block count. A tool span nests under the LangGraph node that called it (found via OpenInference `get_current_span()`), or under the run span outside a graph.
- A run that loops over units of work outside a graph opens a `chain_span()` per unit, so its tool and LLM spans nest under it, and sets a JSON output with `set_json_output()` that explains the outcome. The `refresh` run has one `refresh.company` span per company (attributes `company.id`, `company.domain`, `company.careers_url`, `company.ats`; output its counts and summary), with the ATS spans under it. A careers page that loaded with no postings summarises as `no ats` (plus `N closed` when roles it once listed closed), not `0 roles`. The `enrich` run has one `enrich.company` span per company: `filled` (field to source URL), `empty` (field to reason: `linkedin_no_match`, `not_in_sources`, `dropped`, `search_failed`, `no_sources`, `llm_no_reply`), `already_set`, `dropped` (fact, source URL, `unknown_source` / `quote_not_found` / `bad_value`, quote), LinkedIn rejection counts, Companies House accounts label, size source, sources sent and blocked counts.
- Exa calls (slice 26a, `integrations/exa/`) each open one tool span (`exa.webset.create`, `exa.webset.search`, `exa.items.list`, `exa.import.create`, `exa.search`) with `exa.*` attributes (ids, status, found, analyzed, `exa.dashboard_url`, `exa.cost_dollars`). `exa.search.wait` records each poll as a span event, not a span. Outputs never hold page text, `properties.content` or logo URLs, and URLs go through `trace_url()` (now in `app/tracing.py`). `app/tracing.py` loads `langchain_core.runnables` itself, so spans nest correctly outside LangGraph.
- Structured LLM calls go through `call_llm()`, which calls `ChatOpenAI.ainvoke(messages, response_format=schema)` directly and validates the reply. That gives one LLM span named `<node>.llm` per call; `with_structured_output` is not used because it adds about ten wrapper spans per call.
- Name spans and LLM calls clearly (`discovery.plan`, `discovery.item`, `score_fit.llm`), since names are how a trace is read. Discovery no longer uses LangGraph (slice 26b); the LangChain instrumentation still traces every `ChatOpenAI` call.
- Privacy: no secrets in span attributes. When personal data arrives in later releases, hide inputs and outputs on those spans via OpenInference trace config.
- Roles only: research notes and signal summaries never store people's names, only their roles ("a new CFO"). Known limit: `evidence.extract` keeps verbatim source text, which may contain names; the public demo uses fictional seed data.
- Retention: keep traces for 30 days in production.
- Local: run Phoenix with `uvx --from arize-phoenix phoenix serve` (UI on http://localhost:6006, traces stored in local SQLite). No Docker needed.
- Only `arize-phoenix-otel` and the OpenInference instrumentation packages go in `pyproject.toml`. The `arize-phoenix` server is never a project dependency; uvx runs it in isolation.
- Production: self-hosted Phoenix container (official `arizephoenix/phoenix` image) with auth on, using a separate `phoenix` database.
- Evaluation (slice 12): use Phoenix datasets and experiments to compare discovery results against hand-picked good-lead examples.

### Streaming
- Long work runs in the worker, never in a request.
- Nodes and handlers call `emit_event(conn, org_id, run_id, kind, message, data)` to write `run_events`. Handlers get an autocommit connection, so each event is visible to the stream at once.
- `GET /runs/{run_id}/events` streams Server-Sent Events until the run finishes, polling about once a second. Events carry ids so clients can resume with Last-Event-ID.
- The stream authenticates with `get_stream_user` and polls on short `open_conn()` transactions, so no pooled connection is held for the life of a stream.
- The worker writes a run's final event before its final status, and the stream reads status before events, so a finished stream never misses the last event.
- Browser `EventSource` cannot send an Authorization header, so the frontend reads the stream with fetch and the Bearer token. Never put tokens in query strings.
- Postgres LISTEN/NOTIFY only if polling proves too slow.

### Background work
- API inserts a `runs` row with status `queued`. `kind` is checked against `RUN_HANDLERS` in the API, not by a DB constraint, so new job kinds need no migration.
- At most one queued or running run per project and kind (partial unique index); a second request gets 409.
- Worker claims with `SELECT ... FOR UPDATE SKIP LOCKED`, sets `running`, calls the handler, then `done` with stats or `failed` with error.
- Handlers are safe to rerun. Handler signature: `async def run(conn, run: dict) -> dict` returning stats.
- Follow-up: requeue runs left in `running` by a crashed worker.
- Discovery is capped by Exa spend (run and monthly budgets, enforced while a search runs) and by score batches per run.

### Supabase
- Frontend never uses the Data API. RLS enabled with no policies on every table.
- App connections disable the asyncpg statement cache if using the transaction pooler.
- Alembic uses the session pooler (port 5432), since the direct `db.<ref>.supabase.co` host is IPv6 only. The app uses the transaction pooler (port 6543).

### Domain rules
- 'verified_live' only from ATS feeds or careers pages, never search.
- Companies unique per org by canonical domain: the registrable domain from `canonical_domain()` in `companies/domains.py` (tldextract with its bundled suffix list, never fetched), so `careers.acme.co.uk` is `acme.co.uk`. Exclusions use the same function. Exclusion categories are labels: every category blocks discovery the same way. Brands and subsidiaries via `company_aliases`: any org member can add a `brand` or `subsidiary` alias on the company page (`companies/aliases.py`), and remove it, both audited; `redirect` is system-only. An alias can't be the company's own domain (422), another company's main domain or another company's alias (409); merging two companies is not supported.
- Company upserts only fill blank fields, and re-linking a company to a project never changes its status, so reruns never overwrite consultant edits.
- Store short extracts and links as evidence, never full descriptions or page copies.
- Enriched values always carry a source in `field_sources` and `evidence`; aggregator and people-data sites never count as a source.
- Polite fetching: timeouts, rate limits, clear user agent, no bypassing blocks or logins. Respect source terms.
- No LinkedIn scraping or automation.
- Scores always include reasons and evidence.
- User changes go to `audit_log`, and to `vacancy_events` for vacancies. Audit rows name the project (`project_id`) or company (`company_id`) they belong to in before/after, so per-entity history can find them; vacancy rows also carry `vacancy_title`.

### Testing
- pytest and pytest-asyncio.
- No external API calls in tests: saved fixtures and a mocked LLM.
- Job source parsers written against real saved fixtures first.

## 6. Schema

Every tenant table has `org_id`. Timestamps are `timestamptz`.

### Accounts
- **organisations**: id, name, is_demo (set only by the demo seed, slice 27a), created_at
- **profiles**: id (Supabase auth user id), org_id, full_name, role (`admin`, `consultant`), created_at

### Stage 1: projects
- **projects**: id, org_id, name, owner_id, status (`active`, `paused`, `archived`), target_volume (default 100), search_frequency (`default`, `daily`, `weekly`, `manual`; discovery), refresh_frequency (`default`, `every_4_hours`, `every_12_hours`, `daily`, `weekly`, `manual`; vacancy refresh), run_time (`default` or `HH:MM`, UK time); `default` in any of the three means the org's setting and is what new projects start on, criteria (jsonb, `ProjectCriteria`), criteria_changed_at (nullable; set when criteria change), exa_webset_id (the project's Exa webset; slice 26b), created_at, updated_at
- **project_members**: project_id, profile_id, org_id, role (`owner`, `collaborator`), created_at; primary key (project_id, profile_id)
- **targeting_templates**: id, org_id, name (unique per org), criteria (jsonb, `ProjectCriteria`), created_by, created_at, updated_at
- **exclusions**: id, org_id, kind (`company`, `domain`), value, category (`client`, `live_assignment`, `do_not_contact`, `restricted`, `other`), reason, created_by, created_at; unique (org_id, kind, value)

### Stage 2: companies
- **companies**: id, org_id, name, domain (unique per org), website, linkedin_url, hq_location, sector, summary, size_band, funding_note, funding_stage, funding_date, operating_geographies (text[]), companies_house_number, careers_url, ats_provider, ats_board, ats_origin (`consultant`, `detected`, `probed`; null with no board), field_sources (jsonb `{field: source_url}`, the evidence behind each enriched field), enriched_at, refresh_frequency (`default` = follow its projects, `every_2_hours`, `every_4_hours`, `every_12_hours`, `daily`), last_refreshed_at (when a refresh run last processed it, whatever it found), signals_checked_at (when a `signals` run last checked its news without a failed search or LLM reply), roles_searched_at (when a refresh last searched the web for its roles; slice 19), created_at, updated_at
- **company_aliases**: company_id, org_id, alias_domain, kind (`brand`, `subsidiary`, `redirect`), created_at; primary key (org_id, alias_domain)
- **project_companies**: project_id, company_id, org_id, status (`new`, `researching`, `monitoring`, `priority`, `excluded`, `archived`), fit_score (0 to 100), fit_reasons (jsonb), added_by (`ai`, `user`), approved_by, exa_item_id (the webset item that found it), review_flags (jsonb list of `{code, detail, values, source_urls}`; slice 26b), created_at, updated_at; primary key (project_id, company_id). fit_reasons is a list of `{reason, evidence_url}`
- **evidence**: id, org_id, company_id, vacancy_id (nullable, set when the evidence is a job advert), source_url, source_type (`website`, `news`, `search`, `companies_house`, `ats`), extract (max 500 chars), published_at, retrieved_at; unique (company_id, source_url)
- **company_signals**: id, org_id, company_id, kind (`funding`, `expansion`, `leadership_hire`, `acquisition`, `product_launch`, `headcount_growth`, `restructuring`, `other`), summary (one sentence, max 300), published_at (the article's date), source_url, evidence_id (the article's `news` evidence row; set null if it is deleted), created_at; unique (company_id, kind, source_url), index (company_id, published_at desc)
- **company_research**: id, org_id, company_id (cascade), project_id, run_id, effort, summary, notes jsonb (overview, ownership, funding, recent_developments, leadership_changes, hiring_signals, bd_angle, open_questions; list items each with a source URL), sources jsonb (grounding citations: url, title, field), cost_dollars, cost_source, created_at. Research notes from one Exa Agent run; never company facts. Slice 26f

### Stage 3: vacancies
- **vacancies**: id, org_id, company_id, source, source_job_id, url, title, location, workplace_model, employment_type, seniority, description_extract, posted_at, first_seen_at, last_verified_at, last_seen_at (search roles only: when a search last returned it), changed_at, closes_at, status (`verified_live`, `possibly_live`, `closed`, `unverified`), is_agency_ad, duplicate_of (nullable), corrections (jsonb, consultant overrides by field), created_at, updated_at; unique (company_id, source, source_job_id)
- **project_vacancies**: project_id, vacancy_id, org_id, relevance_score (0 to 100), score_reasons (jsonb, list of `{reason, evidence_url}`), score_dimensions (jsonb, list of `{dimension, score, reason}` for sector, location, seniority, commercial, agency_demand in that order; empty for manual roles), own_role, review_status (`new`, `reviewed`, `dismissed`), scored_at, created_at, updated_at; primary key (project_id, vacancy_id)
- **vacancy_events**: id, org_id, vacancy_id, kind (`first_seen`, `verified`, `changed`, `closed`, `reopened`, `edited`), data (jsonb), actor_id (nullable, null = system), created_at

### System
- **runs**: id, org_id, project_id, created_by (nullable, null = system), kind (`demo`, `llm_demo`, `discovery`, `refresh`, `enrich`, `signals`), status (`queued`, `running`, `done`, `failed`, `cancelled`), payload (jsonb), stats (jsonb), error, created_at, started_at, finished_at
- **run_events**: id (bigint identity, used as SSE event id), org_id, run_id, kind, message, data (jsonb), created_at
- **org_settings**: org_id (primary key), discovery_frequency (`daily`, `weekly`, `manual`), refresh_frequency (`every_4_hours`, `every_12_hours`, `daily`, `weekly`, `manual`), run_time (`HH:MM`, UK time), weekly_day (Monday = 0), exa_monthly_budget_dollars (nullable; null = `EXA_MONTHLY_BUDGET_DOLLARS`, 15; slice 26e), updated_by, updated_at. The org's default schedule and Exa cap; no row means the defaults in `schedules/rules.ORG_DEFAULTS` (discovery weekly since slice 26e, refresh daily, 07:00, Monday). Saved rows keep what an admin chose. Admins edit both at /settings
- **worker_heartbeats**: worker_id (`hostname:pid`, primary key), started_at, last_seen_at. Not tenant data: workers serve every org, so it has no org_id and holds no run or org ids. Each worker beats every `worker_heartbeat_seconds` (15) and deletes its row on a clean stop; the Activity page counts it gone after three missed beats
- **exa_calls**: id, org_id, project_id (nullable), run_id (nullable), kind (`webset`, `webset_search`, `import`, `enrich_webset`, `search`, `preview`, `agent`), exa_id, status, cost_dollars (starts at our estimate, replaced by Exa's reported `costDollars` when the call finishes), cost_source (`estimate`, `exa`), units (jsonb counts, never page text), dashboard_url, created_at, finished_at. Monthly spend counts from the 1st in UK time (`spend/queries.month_spend`) against the org's cap (`spend/queries.monthly_cap`). Slice 26a
- **discovery_previews**: id, org_id, project_id (cascade), created_by, criteria (the project's company criteria at preview time, role fields left out), plan (query and tagged criteria), created_at. One row per discovery preview; a run started with its `preview_id` sends Exa that plan (`fix/discovery-previewed-plan`). Each new preview deletes the project's previews older than 24 hours, which no run can use (`fix/discovery-preview-cleanup`)
- **audit_log**: id, org_id, actor_id (nullable), entity, entity_id, action, before (jsonb), after (jsonb), created_at

## 7. Core flows

### Discovery (slice 26b: Exa Websets)

```mermaid
flowchart TD
    A["budget check: month spend, count from caps"] --> B["plan: query and up to 5 tagged criteria (fast LLM)"]
    B --> C["exclude import: domain exclusions and project companies"]
    C --> D["project webset: create on first run, else append a search"]
    D --> E["wait: live progress and cost estimate, cancel at the caps"]
    E --> F["each item: keyword, exclusion, site and final domain, dedupe, Companies House, conflict flags"]
    F --> G["score_fit in batches of 10 (smart LLM)"]
    G --> H["save as 'new' with sources, evidence and review flags"]
    H --> I["queue enrich"]
```

- Handler `discovery` in `companies/discovery/handler.py`: plain functions in a straight line, no LangGraph (Exa does the search loop). Files: `plan.py` (brief to Exa query, criteria and the fixed `ENRICHMENTS`), `exa_search.py` (exclude import, webset, search, wait), `items.py` (pure: item to candidate), `gates.py` (pure rules), `checks.py` (one item through the gates), `scoring.py`, `save.py`, `budget.py`.
- **Plan**: one fast LLM call turns the brief into an Exa query and at most 5 criteria, each tagged `hq`, `sector`, `funding`, `size`, `ownership` or `other`, so verdicts can be compared with facts. Only company criteria reach it: target roles, role exclusions, seniority and workplace models are for vacancy matching, and as Webset criteria they rejected almost every company (26b live check: 1 found of 30 after 2,078 analysed). Rules come from the listed fields; the description stands in for sector, location, size or stage only when that field is empty, and never adds qualitative rules ("fast-growing", "likely to hire"). One subject per rule, and locations are alternatives, so the HQ rule names the country, not a city (`fix/discovery-criteria-strictness`). The LLM still wrote growth rules, so `plan.drop_unlisted` drops any `other` rule unless the project lists growth signals, competitors or keywords (`plan_rules_dropped` in stats, shown in the preview). A bad reply falls back to the description with no criteria. Funding criteria include a recency window (`EXA_FUNDING_RECENT_YEARS`, 3); ownership criteria include independence.
- **Enrichments** are fixed in code: funding stage and ownership (`options` format, so values map to ours), funding date, headcount, HQ city and country, careers URL, operating countries. HQ, headcount and countries ask for the company's own site, press or registry filings, not LinkedIn, since Exa often cites only LinkedIn for them.
- **One webset per project** (`projects.exa_webset_id`, `externalId` = project id; a 409 on create means it exists and is reused). Each run adds a search with `behavior: append`, which never returns the webset's existing items (26a live check). An exclude import (org domain exclusions plus the project's companies, by URL) is passed as `exclude`, reused while its content hash is unchanged (7 days). Name-only exclusions cannot go to Exa; our gate applies them.
- **Spend**: the count asked for is the target capped by `EXA_DISCOVERY_MAX_COUNT` (50), the run budget and what is left of the month, each divided by `EXA_COST_PER_ITEM_ESTIMATE` (0.07). Exa reports a search's cost only when it ends, so every poll estimates the cost so far (`EXA_COST_PER_ANALYZED_ESTIMATE` x analysed + per-item estimate x found) and the search is cancelled at the run cap (`EXA_RUN_BUDGET_DOLLARS`, 3) or what is left of the month (`EXA_MONTHLY_BUDGET_DOLLARS`, 15), keeping what it found and letting those items' enrichments finish (up to 5 minutes). A run with no budget left makes no Exa call. Progress lines show the estimate against the cap; stats carry `exa_cost_estimate`, `exa_cost_dollars` and `exa_cost_source`. The finished search's `exa_calls.units` also keeps Exa's split, `cost_agent_compute` and `cost_search` (research runs too), for refitting the estimates; checked against 8 searches on 22 Nov 2026, the estimate was never below Exa's figure (`fix/exa-cost-breakdown`). Searches stop after `EXA_MAX_WAIT_SECONDS` (1800) running or `EXA_QUEUE_WAIT_SECONDS` (1800) queued, since the account runs one Websets operation at a time.
- **Org cap (slice 26e)**: every budget check (discovery's count and its live stop, the search budget, enrichment) takes the month's cap from `spend.monthly_cap`: the org's `org_settings.exa_monthly_budget_dollars`, else the setting. Admins set it in Settings (`GET/PUT /settings/exa-budget`, audited on `org_settings`).
- **Scheduled runs (slice 26e)**: `cron.queue_due` queues discovery with payload `{"scheduled": true}`; such a run asks for the smaller of `EXA_SCHEDULED_COUNT` (20) and the project's target, appended to its webset like any later run. A scheduled run with no budget left finishes `done` (`monthly_budget`) and counts as its slot's run. Discovery defaults to weekly: about 20 companies a week per project.
- **Preview (slice 26e)**: `POST /projects/{id}/discovery/preview` (edit rights; refused at the monthly cap) compiles the plan and calls Exa's `POST /websets/v0/websets/preview?search=true` with the query only (`entity` company, count 10). It returns our criteria with their tags, Exa's own reading of the query and up to 10 sample companies, deduped by domain. Preview takes no criteria, so the samples cannot show criteria that are too strict; the dialog leads with the criteria. One `exa_calls` row of kind `preview` (Exa reports no cost: the $0.01 estimate). The plan is saved in `discovery_previews` and its id returned; the dialog's "Find companies with these criteria" starts discovery with `{target, preview_id}`. The run (`discovery/previewed.run_plan`) uses the saved plan when it is the same org and project, under 24 hours old and the company criteria are unchanged (`plan_source: preview`); otherwise it compiles a new plan and says why (`preview_stale`: `criteria_changed`, `expired`, `not_found`). Scheduled runs and the plain "Find companies" compile their own (`fix/discovery-previewed-plan`).
- **Crash safety**: the search's `exa_calls` row (with the criteria tags) is written as soon as Exa returns its id; a rerun of the same run resumes that search.
- **Gates, per item**, each in a `discovery.item` span whose output gives verdicts, facts with references and whether each was kept, gate results, flags and outcome:
  - invalid domain or name, or any `no` verdict: dropped;
  - exclusion keywords match whole words and phrases only (`gates.keyword_hit`), against name, description, Exa's about text and industry ("pharma" does not exclude an online pharmacy);
  - exclusions by domain and name;
  - the homepage must load; the **final domain after redirects** is the company's domain and the one Exa gave is saved as a `redirect` alias, so one company is never saved under several domains;
  - repeats in the run (by domain or `normalise_name()`) and companies already in the project are dropped; a same-name company already in the project on another domain is not saved again, and that company gets a `possible_duplicate` flag;
  - Companies House: the number the site prints, verified as before.
- **Facts and flags**: a fact whose references are all on `BLOCKED_DOMAINS` (LinkedIn, funding databases, people data) is dropped. `gates.conflict_flags` flags Exa contradicting itself: a passed funding criterion with a non-venture or off-list stage (`funding_stage_conflict`), a passed recency criterion with an older round or a future date (`funding_date_conflict`), HQ country disagreeing across Exa's profile, its enrichment and the project's locations (`hq_conflict`), headcount 2.5x off the profile or outside the project's sizes with 20% slack (`size_conflict`), ownership against the criterion or the project's ownership (`ownership_conflict`), and `unclear_<checks>` verdicts. Flags go to `project_companies.review_flags` (`{code, detail, values, source_urls}`); the disputed field stays blank. Flags stay as history; the UI shows "Needs review" while the status is `new` or `researching`.
- **Scoring and save**: the smart model scores in batches of 10 (`DISCOVERY_SCORE_BATCHES`, 10 batches), seeing verdicts (marked unverified), kept facts and flags; reasons may only link references and evidence we hold. Below `DISCOVERY_MIN_FIT_SCORE` (50) is not saved. Saves fill blanks only; `field_sources` come from each fact's first kept reference (the homepage for a careers link it printed); each reference becomes `website` evidence on the company's domain, else `search` evidence, with the enrichment's reasoning as the extract. A careers URL from Exa is kept only on the company's domain or an ATS host. The project link stores `exa_item_id`. Then `enrich` is queued for the new companies (LinkedIn and the company number from the site).
- Stop reasons: `completed`, `run_budget`, `monthly_budget`, `timeout`, `canceled`, `no_results`.

### Company enrichment

- Handler `enrich` in `companies/enrichment/handler.py`. Payload `company_ids` names companies; otherwise the project's companies not `excluded` or `archived`, with a blank LinkedIn, size, funding or geographies field, not tried in the last `ENRICH_RETRY_DAYS` (30), best fit first, at most `ENRICH_MAX_COMPANIES` (100). Discovery queues one for the companies it saved when it finishes (system run); if one is already active it is skipped and the default selection catches up later. The project page has "Fill company details"; the company page has "Fill details" when opened from a project (`?project=`).
- `gather_company` (`enrichment/enrich.py`) is network only, run `ENRICH_CONCURRENCY` (5) at a time; the handler writes each result in turn on the one connection. Only blank fields are looked up, so a filled field costs nothing.
- Everything is anchored to the company website, the one thing we trust. `enrichment/site_pages.py` reads it (slice 16b): the homepage, then a fixed list of paths tried in order (`/about`, `/about-us`, `/company`, `/contact`, `/careers`, `/press`, `/news`, `/legal`), fetched 2 at a time, until `ENRICH_MAX_PAGES` (5) same-site pages have loaded; redirects onto a page already read count once. Each page's main text (`<main>`, `<article>`, else `<body>`; `ENRICH_PAGE_CHARS`, 3,000) is kept. When only LinkedIn or the company number is missing, the cheap path is used: homepage plus up to two fixed pages, as discovery does. A sitemap and LLM page pick was tried in 16b and dropped as too much for the gain.
- LinkedIn: the `linkedin.com/company/...` link on the company's own pages (links or JSON-LD `sameAs`), preferring the slug that matches the name or domain. No link means the field stays empty. No search is ever asked for LinkedIn: matching by name was wrong for about a third of companies.
- Companies House number: the number the site prints, accepted only when Companies House has it as an active company whose name contains the company name or domain label, or equals a legal name the site prints about itself ("a trading name of X Limited", "(c) 2026 X Ltd"; never any "X Limited" near a number), so a payment provider's number on the page is rejected while a brand with another legal name (Abound / Fintern Ltd) passes. It replaces a stored number that differs: consultants cannot edit this field, so stored numbers only came from discovery. A verified number gets a `field_sources` entry and is not checked again.
- Size: the verified company's accounts type (micro, small, medium; `full` and `group` say nothing reliable and are skipped). Otherwise a headcount quoted from an anchored source, banded in code.
- Funding, headcount and geographies: the homepage and the pages read (own pages at up to 3,000 chars each) go to one fast LLM call (`EnrichmentFacts`); each fact must cite a page we supplied (ignoring an added "www." or trailing slash) and quote its text, or it is dropped (`stats.dropped`). Ownership stages include `Acquired`. No web search since slice 26c.
- **Exa (slice 26c)**: after the site pass, companies with no Exa webset item on this project (uploads, manual adds, Tavily-era rows) that still miss size, funding, HQ or geographies go to Exa together: one CSV import, then a webset created from it with no search and only the enrichments those fields need (`enrichment/exa_facts.py`, definitions shared with discovery's `plan.ENRICHMENTS`). Companies discovery found skip this: their facts came with their search. The count is capped by the run budget and what is left of the month at `EXA_COST_PER_ITEM_ESTIMATE`; the rest wait for a later run (`exa_skipped_budget`). The wait ends when every imported company has a finished result for each enrichment, or the webset is idle (import-built websets report idle minutes after their items are done). Facts go through discovery's blocked-source and conflict rules (HQ, size and ownership; funding rules need a criteria verdict, which import items lack); a conflict becomes a review flag on the project link and the field stays blank. Exa reports no cost for import-built websets, so their `exa_calls` row keeps the estimate.
- **Companies House by name (slice 26c)**: when the site prints no verifiable number, `enrichment/registry_search.py` searches the registry by name and accepts only one active company whose normalised name equals the company's or a printed legal name, whose registered locality or postcode area matches the HQ, and whose profile verifies. A miss raises no flag: brands often trade under another registered name and keep their registered office away from the HQ (all 8 misses in the 26c live check were UK-registered).
- HQ: a blank `hq_location` is filled from Exa's HQ city and country with its source, and counts toward "worth enriching". A site that does not load leaves the company to retry on the next run.
- Blocked as sources (`BLOCKED_DOMAINS`, `companies/sources.py`): linkedin.com, tavily.com (its aggregated profiles have no primary source and unreliable dates) people-data brokers (leadiq, zoominfo, rocketreach, apollo, lusha, signalhire, contactout, seamless.ai), funding databases (crunchbase, tracxn, pitchbook, dealroom, cbinsights: licensed data, S2.07) and company-profile aggregators (clay, owler, craft, growjo, getlatka). Found in the slice 16a and 16b live runs.
- The `enrich.company` trace has `website.site_pages` (each path tried, whether it loaded, chars of text, or the page it duplicated) and `own_search`, never page text. Roles only (see Tracing, Privacy): nothing stored names a person. Page text, which may hold names, goes to the LLM and Phoenix, never to logs.
- Writes: `fill_company_fields` coalesces each column, merges `field_sources` with existing keys winning, and sets `enriched_at` unless a lookup failed (so failures retry on the next run). Sources go to `evidence`.

### News signals (slice 20)

- Handler `signals` in `features/signals/handler.py`. Payload `company_ids` names companies (any project status but `excluded` or `archived`) and checks them now; otherwise the project's `monitoring` and `priority` companies whose `signals_checked_at` is blank or older than `SIGNALS_RECHECK_DAYS` (6), so a company shared by several projects is searched once a week (`skipped_recent`). Least recently checked first, at most `SIGNALS_MAX_COMPANIES` (100), `SIGNALS_CONCURRENCY` (5) at once; lookups run in parallel and writes happen one at a time. The project's run controls have "Check news"; the company page has "Check news" when opened from a project.
- Per company (`signals/gather.py`, one `signals.company` span): one Exa news search (slice 26d: `category` news, a plain description of the company with its domain, `excludeDomains` = `BLOCKED_DOMAINS`, `startPublishedDate` a year back on the first check and 31 days after), charged to the run's search budget (`spend/search_budget.py`: the run budget or what is left of the month; companies past it wait for the next run, `budget_skipped`; one `exa_calls` row per run). Articles with no date, or older than `SIGNALS_MAX_AGE_DAYS` (365), are dropped (`articles_dated_out`); dates are ISO or RFC 2822 (`companies/evidence.parse_date`). Anchoring is enrichment's: an article on or naming one of the company's domains counts; one that names the company but not a domain goes to the `ArticleMatches` check against the homepage title and description (homepage fetched only then); with no homepage, only anchored articles count. One fast LLM call (`SignalList`) sees the articles and the company's signals from the last year, so one round reported by five outlets is one signal and a known event is not repeated. Each signal must cite an article we supplied and quote its text (`quoted_source`), or it is dropped (`dropped`). The date is the article's, never the LLM's. Summaries never name a person, only their role; they go to traces, never logs.
- Each kept article becomes `news` evidence and each signal a `company_signals` row linked to it (on conflict do nothing). `signals_checked_at` is set only when the search and LLM reply both worked, so a failure retries next run.
- Scheduling: `signals` runs weekly on the org's weekly day at the project's run time, for active projects that monitor a company and whose effective refresh frequency is not `manual`. It has no setting of its own. The Activity schedule table has a "News signals" column and "Run schedule check now" counts it.
- Vacancies: `GET /projects/{id}/vacancies` gives each role `signals`, its company's newest 3 from the last `SIGNALS_RECENT_DAYS` (90), as its hiring signals (S3.09), shown under "Hiring signals" in the vacancy details. Scoring adds the same signals to each role's prompt as "company news" lines, and agency demand weighs them. A scored role whose company gains a signal published within those 90 days after it was scored is a scoring candidate again. `GET /companies/{id}/signals` lists all of a company's signals for its "News and signals" card.
- Project feed (slice 20b): the project's "Signals" tab (`?tab=signals`) reads `GET /projects/{id}/signals?days=&kind=&without_roles=`. It lists signals at the project's companies that are not `excluded` or `archived`, newest first, at most 500. `days` is 30, 90 (default) or 365; anything else is 422. Each row carries the company's name and status and `relevant_roles`: its open roles (`verified_live` or `possibly_live`) this project scored at or above `VACANCY_MIN_RELEVANCE_SCORE` and has not dismissed. `without_roles=true` keeps companies with none: the pre-vacancy leads. A company never refreshed also counts as none.

### Company research (slice 26f: Exa Agent)

- Handler `research` in `features/research/handler.py`, payload `{company_id}`; the company must be linked to the run's project in the org. Started from "Research this company" on a company page opened from a project.
- One Exa Agent run (`integrations/exa/agent.py`: `POST /agent/runs`, polled with `GET /agent/runs/{id}`, cancelled at `EXA_MAX_WAIT_SECONDS`). Effort `EXA_AGENT_EFFORT` (`medium`, a fixed $0.10; `agent.EFFORT_PRICES`), `budget.maxCostDollars` 1 so paid contact lookups are capped. Query: company name and domain, the project description and target roles. System prompt: own site, press and registry first; no LinkedIn or data brokers; people by role only, never names or contact details; empty rather than guessed.
- Output follows `research/shapes.OUTPUT_SCHEMA` (no contact or name fields; a name the agent adds anyway is dropped when read into `LeadershipChange`). `research/checks.py` drops list items whose URL is not http(s) or is on `BLOCKED_DOMAINS`, and flattens grounding citations into sources the same way (`dropped_items`, `dropped_sources` in stats). The checked notes go to `company_research`; nothing fills company fields.
- Spend: refused before Exa when the month's spend plus the effort's price passes the org cap (`stop_reason: monthly_budget`); one `exa_calls` row of kind `agent`, replaced by Exa's `costDollars.total`. A failed or timed-out Agent run fails the run and keeps its cost.
- Tracing: `research.company` chain span (notes as output, never logs), tool spans `exa.agent.create` and `exa.agent.wait` (polls as events). No per-search child spans: Exa documents no tool events.
- `GET /companies/{id}/research` (any org member) lists notes newest first; the company page's Research card shows the newest and folds older ones.
- Live check (22 Nov 2026, Modulr): 64 s, 15 sourced items, 15 sources (14 the company's site, 1 Companies House), none dropped, no contact details; $0.10 reported and $0.10 off the balance at once.

### Demo data (slice 27a)

- `features/demo/`: `data.json` (fictional dataset), `build.py` and `history.py` (plain functions turning it into rows per table, dates as days before now), `seed.py` (CLI: `create`, `load --org-id`).
- `load` refuses an org without `is_demo` and needs an admin profile to own the projects; it deletes every table with `org_id` for that org (walking `metadata.sorted_tables` in reverse; organisations and profiles kept) and inserts the dataset, so it doubles as a reset and covers new tables without edits.
- Every URL is on a reserved `.example` domain; companies carry no Companies House number, since the UI links numbers to the real register. Signals and research name people by role only. `verified_live` roles come only from ATS sources.

### Demo replay mode (slice 27b)

- `DEMO_MODE=replay` (default `off`). `http.get_http_client()` returns an httpx `MockTransport` client over `demo/replay_http.handle`, and `call_llm()` answers from `demo/replay_llm.reply`; `exa/client.api_key()` returns a dummy. Integrations import the demo feature only inside those branches.
- Answers are built from `data.json` (the seed's own data plus a `replay` section), not stored recordings: ATS feeds in each provider's format (`demo/feeds.py`) list the seeded open roles minus the replay's closes plus its new roles; Exa news search returns the replay's articles for the company the query names; Exa Agent runs complete at once with the replay's notes, or a fallback note; Exa reports $0.
- The seed builds its ATS roles by running the generated feed entries through the real parsers (`feeds.parse_job`) and seniority from the title, and scores through the app's own rules (`matching.rule_reason`, `scoring.filtered_row`), with `scored_at` after the seeded news. So a replayed refresh adds exactly the replay's roles, rescores nothing else, and a second refresh records no events.
- LLM replies match on what the prompt names (role title and company, article URL), not on its wording: `score_relevance`, `extract_signals`, `match_articles`. Any other node gets None (a skipped step) and a `demo replay miss` warning.
- `demo/limits.demo_refuses()`: discovery, enrich and llm_demo are refused in replay (409 from `POST /runs` and the discovery preview; the worker fails such a run with the same message). The demo org's discovery and vacancy refresh are manual (news follows refresh), so the scheduler never runs the demo by itself: each visitor starts runs and sees the replayed roles and signals appear.
- `GET /me` returns `demo_mode`; the app shell shows a banner.
- Worker scope (`fix/demo-worker-scope`): with no single org, the run claim and the scheduler's project and company lists cover only `accounts.queries.mode_org_ids()`: demo orgs in replay, real orgs otherwise. A replay worker never answers a real org's run from demo data, and a live worker never sends a demo org's run to real sites, even when both share one database.

### Public release and hosted demo (step 5)

- Public repo `sheddyboy/hiring-radar` (MIT), first published from an export of main with no history. CI (`.github/workflows/ci.yml`) runs ruff, pytest and the frontend lint, typecheck, test and build on every push and PR.
- Hosted demo on free tiers: a separate Supabase project, Render for one container running the API and replay worker (`backend/Dockerfile`, `start-demo.sh`, `render.yaml`), Vercel for the frontend. `NEXT_PUBLIC_DEMO_EMAIL` and `NEXT_PUBLIC_DEMO_PASSWORD` show "Try the demo" on the login page in place of Microsoft sign-in.
- `.github/workflows/demo-reset.yml` reloads the demo org and resets the shared password nightly through Supabase's admin API; it does nothing without its secrets.

### Company list upload

- `POST /projects/{id}/companies/import` (`companies/imports.py`) takes `{csv, status}`. The browser reads the file as text; the backend parses it with stdlib `csv`, so no multipart upload. Header row required, matched case-insensitively (`Careers URL` = `careers_url`): `name` plus `domain` (falls back to `website`), optional `careers_url`, `linkedin_url`, `hq_location`, `sector`; other columns ignored. At most 1000 rows and 1 MB.
- Same rules as a single add: rows are validated by `CompanyIn`, an alias domain resolves to its company, excluded companies (by domain, main domain or name) are skipped, companies already in the project keep their status. Rows repeating a domain or company are skipped. The response counts added, already in project and excluded, and lists every skipped row with its reason.
- Status is chosen per upload (`new`, `researching`, `monitoring`, `priority`); Monitoring and Priority set `approved_by` to the uploader.
- Batched: one query each for existing companies, exclusions and project links, then bulk upsert, link and audit (`bulk: true`), so an upload is a fixed handful of queries. 1000 rows took about 2 s against the remote dev database; per-row queries would have taken minutes.

### Targeting templates

- `templates/` holds org-wide saved criteria; volume and frequencies stay per project. Anyone in the org lists, uses and creates them; only the creator or an admin renames, replaces or deletes (403 otherwise; another org's template is 404).
- `POST /templates` returns 409 on a taken name instead of overwriting; the "Save as template" dialog on a project then offers to replace that template's criteria with `PATCH`, so a replace is always a deliberate second step. There is no template editor: criteria change by saving again from a project.
- The new project page has "Start from template", which remounts the form with the template's criteria. Audit rows use entity `template`; an update's `before` always carries the current name so history can name it.

### Vacancy refresh

```mermaid
flowchart TD
    A["Each monitored company"] --> B{"ATS known?"}
    B -- No --> C["detect_boards from careers page, each checked, else probe_ats"]
    C -- "Board found" --> E["fetch_jobs via SOURCES"]
    C -- "None found" --> P["JSON-LD JobPostings from careers page"]
    P --> F
    B -- Yes --> E
    E --> F["Normalise"]
    F --> G["Rule filter: seniority, live, not agency"]
    G --> H["LLM relevance score with reasons"]
    H --> I["Upsert vacancies, write events"]
    I --> J["Close roles missing from feed"]
    J --> K["Update run stats"]
```

- Sources live in `vacancies/sources/`. Each `fetch_jobs(board)` returns the same job dict: source, source_job_id, url, title, location, workplace_model (`onsite`, `hybrid`, `remote` or null), employment_type, posted_at (timezone aware), description_extract (plain text, max 500 chars). Seniority and the agency flag are derived later, not by sources.
- `fetch_jobs` raises on any failed fetch (unknown board, server error after retries, unexpected body) and never returns `[]` for one, so a refresh can't mistake an outage for every role closing. `[]` means the board really has no jobs; refresh must skip closing roles when a fetch raises.
- Lever boards sit on the global or EU host; a 404 on `api.lever.co` is retried on `api.eu.lever.co`. Unlisted Ashby jobs are skipped.
- Teamtailor (`sources/teamtailor.py`) reads the public `/jobs.rss` feed every Teamtailor career site serves. `ats_board` is a slug (`sokin`, feed on `sokin.teamtailor.com`) or a careers host (`careers.sokin.com`): both serve the same items with the same guids, so switching never duplicates roles. A host must pass `canonical_domain()`, so IPs and `localhost` are never fetched. A feed without the Teamtailor namespace, or broken XML, raises. The guid is the job ID; `remoteStatus` maps `hybrid` to hybrid, `fully` and `temporary` to remote, `none` to onsite; locations are "City, Country" joined with "; ". The feed has no employment type or closing date. Parsed with stdlib ElementTree (expat guards entity expansion).
- Workable (`sources/workable.py`) reads the public widget endpoint `apply.workable.com/api/v1/widget/accounts/<slug>?details=true`. It lists a job once per location, so entries are grouped by `shortcode` (the job ID) and their places joined with "; " (hidden places skipped). Only `telecommuting` says anything about workplace: true is remote, otherwise blank (no hybrid in the widget; Workable's v3 API has it but needs paged POSTs and has no descriptions). `published_on` is a date, stored as midnight UTC.
- `detect_boards(careers_url)` returns every `(provider, board)` the page links, once each in page order, or `[]`: an ATS board URL needs no fetch, otherwise one GET checks the final URL after redirects, then ATS links and embeds in the HTML. A page that loads `teamtailor-cdn.com` assets and links an RSS `/jobs.rss` feed is itself a Teamtailor site and gives that feed's host first; `<slug>.teamtailor.com` URLs, redirects and links give the slug (Teamtailor's own `app` and `www` hosts excepted). `apply.workable.com/<slug>` and `<slug>.workable.com` URLs, redirects and links give a Workable account; `/j/<code>` links name no account and are skipped. No LLM. Finding the careers URL itself is `find_careers_url()` in `companies/website.py`: the homepage's careers link, else `/careers` then `/jobs` when one loads on the company's own site and is not the homepage; at most three GETs.
- A linked board is not trusted blindly: careers pages keep stale links (OakNorth linked a Lever board that 404s) and link subsidiaries (Multiverse linked StackFuel's Ashby board first). `linked_board_ok()` in `sources/probe.py` needs the board to exist (Greenhouse board, Lever postings on either host, Ashby board API), and for Ashby, the website on its hosted page (below) must not be another company's. Teamtailor pages link other companies' Teamtailor sites (Sokin's links `moto.teamtailor.com`), so a linked Teamtailor board must be on the company's domain, or have a feed titled with the company name or with role links on its domain (`not_company` otherwise); only one on the company's own domain may be empty. A Workable account gives its company website (`apply.workable.com/api/v1/accounts/<slug>`), checked with `site_check` like Ashby's `publicWebsite` (`site_mismatch` otherwise): the `plum` account is a smart-home company at `plumlife.com`, while Plum the fintech is `withplum` and its ads never mention its domain. Empty boards pass, since the company's own page linked them. Refresh takes the first linked board that passes, else probes; each one skipped counts as `board_rejected`.
- Handler `refresh` in `vacancies/refresh.py`, one run per project, over its `monitoring` and `priority` companies, one company at a time. A company with no stored board and no `careers_url` first gets one from `find_careers_url()`, saved only if still blank (`careers_found`). Each company then resolves its source in order: a stored `ats_provider` and `ats_board` (set by a consultant or saved earlier), the checked boards from `detect_boards` on the careers URL, `probe_ats` (`sources/probe.py`), then the careers page JSON-LD reader. A detected or probed board is saved only if `ats_provider` is blank, with `ats_origin` `detected` or `probed`. Companies with nothing found and no careers URL, or a provider not in `SOURCES`, are skipped and counted in stats (`no_careers_url`, `unsupported_source`); `probed` counts boards found by probing, `careers_page` companies read from JSON-LD, and `no_ats` careers pages that loaded with no postings. A run with payload `company_ids` refreshes only those companies (still filtered to the run project's monitored ones) and then scores every active project monitoring them, so `save_scores` uses the scored project's id. A run without it skips a company on its own schedule whose `last_refreshed_at` is at or after its latest slot (`up_to_date`, "up to date on its own schedule"). Every company a run processes gets `last_refreshed_at`.
- `PATCH /companies/{id}` lets any member of the org set or clear (both null) `ats_provider` and `ats_board`, written to `audit_log`. It replaces whatever detection saved and sets `ats_origin` to `consultant`; clearing (origin null) makes the next refresh detect and probe again. No fetch in the request: a wrong board shows up as `fetch_failures`.
- Probing tries up to 3 slugs from the domain's first label and the company name (legal suffixes dropped, e.g. `allica`, `allicabank`, `allica-bank`) against Greenhouse, Lever, Ashby, Teamtailor (`<slug>.teamtailor.com/jobs.rss`, accepted when non-empty and titled with the company name or linking roles on its domain) and Workable (accepted when non-empty and its account's website is the company's, or with no website, the jobs mention the domain). A board is accepted only when it belongs to the company: a Greenhouse board name equal to the company name, or the board body naming the company's domain as a host (job URLs or descriptions). Ashby's API names no company and many boards never mention the domain, so an Ashby board is judged by its hosted page (`jobs.ashbyhq.com/<slug>`), which embeds the organisation's `publicWebsite`: accepted when that site is on the company's domain, when the site redirects there (marshmallow.co to marshmallow.com), or when the company's own domain redirects to the site after a rebrand (meetabound.com to getabound.com). The last rule also accepts an acquirer's board when the company's domain now redirects to the acquirer, which is where its roles live. A name alone is not enough: the `primer` board says Primer but its site is primer.com, not primer.io. The site is followed only when it is an http(s) URL with a real domain, since it comes from a third-party page. With no site on the page, the domain-in-body check applies. An empty Lever or Ashby board is never accepted. 404s and errors just mean "not this board". Failed probes are not remembered, so they repeat daily; follow-up if that proves noisy.
- The JSON-LD reader (`sources/careers_page.py`, source `careers_page`, not in `SOURCES`) reads only `<script type="application/ld+json">` JobPostings (top level, `@graph`, `ItemList`). A posting needs a title and a URL on the company's own domain, and is skipped once `validThrough` has passed. Page text is never read, so testimonials and headings can't become roles. Its roles are `verified_live` because they come from the employer's own page. `validThrough` is stored as `closes_at`, the only source of closing dates: Greenhouse, Lever and Ashby publish none. `closes_at` is written on every upsert but is not a tracked field, so a new closing date earns no `changed` event and no rescore. The careers source is never stored on the company, so a real ATS takes over once one is found.
- Vacancies belong to the company, not the project, so projects monitoring the same company share them. Every fetched job is upserted on (company_id, source, source_job_id) as `verified_live` with `last_verified_at` now.
- Events: `first_seen` for a new role, `reopened` when a closed role is back, `verified` when a role seen elsewhere is confirmed by the ATS, `changed` (old and new values) when title, url, location, workplace model or employment type differ. Unchanged roles get no event; `last_verified_at` records the check.
- After a successful fetch, every open role of the company missing from it is `closed` with an event; a careers page that loads counts as a fetch. A failed fetch closes nothing, with one exception: a saved board whose `ats_origin` is not `consultant` that returns 404 or 410 has gone (a stale link, or the company changed ATS). Refresh clears it (`clear_company_ats`, guarded on origin in the query), counts `board_gone`, and looks for a board again in the same run; if nothing replaces it, its roles close, since a 404 is a definite answer. A consultant's board that 404s is kept and counts as `fetch_failures`. A company has one source per refresh, and whichever was read is authoritative, so moving a company from its careers page to an ATS closes the careers page roles.
- Scheduling (slices 16, 21, 22, 23): `cron.queue_due` queues system runs (created_by null) for active projects that are due: `discovery` by the project's discovery schedule, and `refresh` by its refresh schedule if it monitors a company. A schedule is the project's own frequency and run time, else the org's (`org_settings`), with slots in UK time (`schedules/rules.py`): daily at the run time, weekly on the org's weekly day at it, or every 4 or 12 hours counted from it. Due means no run of that kind, of any status and by anyone, since the latest slot, so a consultant's run counts and a failed one retries at the next slot; it also waits half its interval after its last run, so moving the time never runs it twice that day; a project that never ran is due at once; `manual` is never due. Discovery is never more often than daily (LLM and Exa cost) and defaults to weekly (slice 26e). Projects with an active run of the kind are skipped. Every worker runs `queue_due` on start and every `schedule_check_seconds` (300; 0 turns it off), so runs start within 5 minutes of their slot; several workers or `uv run python -m app.cron` at once are safe. The Activity page shows each project's state from the same rules, and its "Run schedule check now" (`POST /activity/schedule-check`) runs the check for the caller's org, audited as entity `schedule`. `SCHEDULES_ENABLED=false` (set in dev) stops workers queuing scheduled runs; runs people start, the Activity button and `app.cron` still work, and the UI shows a "Schedules off" badge, a banner on Activity and Settings, and "Paused" next due times. A queued run can be cancelled (`POST /runs/{id}/cancel`, same rights as starting one; `POST /activity/cancel-queued` for admins); it becomes `cancelled`, writes a run event and an audit entry, and counts as the slot's run, so the schedule doesn't queue it straight back. Running runs can't be cancelled yet.
- Company schedules (slice 24): a company may have its own `refresh_frequency`, set on its page (`PATCH /companies/{id}/refresh-schedule`, any member, audited as `update_refresh_frequency`). Every 2 hours is offered for companies only. Slots use the org's run time and weekly day. Due counts from the later of `last_refreshed_at` and the latest refresh run whose payload names the company, so a run that failed before reaching it waits for the next slot; the half-interval wait applies. After the project pass, `cron.queue_due_companies` groups due companies by a host project (their first active monitoring project by name, found by a join on their own `project_companies` rows) and queues one `refresh` run per host with payload `company_ids`. If the host's refresh is already active it counts as skipped: that run reaches them anyway. The company page shows the schedule, last checked and next refresh (`refresh_state` is `not_monitored` when no active project monitors it); Activity lists companies on their own schedule; "Run schedule check now" reports `company_refresh` counts.
- Scheduled discovery uses payload `{}`, so it aims for `target_volume` within the discovery caps; its companies land as `new` and the project page links to them ("N new companies to review"). Moving one to `monitoring` or `priority` is the approval and sets `approved_by`.
- Matching runs at the end of each refresh (`vacancies/matching.py`, `vacancies/scoring.py`). Seniority comes from title keywords (`junior` to `executive`, default `mid`) and is stored on every upsert. A project's `seniority_levels` set its lowest level, and everything above it passes; none named means all but `junior`.
- The rule filter (`rule_reason()` in `vacancies/matching.py`) only keeps live, non-agency roles at an allowed seniority (or whose title names one of the project's `target_roles` as a whole word or phrase: "Engineering Manager" has no level word, so it reads as `mid`), whose title has no whole-word match for an `exclude_role_keywords` entry ("Sales" rules out "Head of Sales", not "Salesforce Admin"), and whose `workplace_model` is in `workplace_models` when both are set; a role with no known model passes and the LLM weighs it. The only title rules are `exclude_role_keywords` (out) and `target_roles` (past the level check), and there are no location rules: "UK" against "London" and "CFO" against "Chief Financial Officer" need the LLM. `exclude_keywords` describe companies, not roles.
- Roles that pass and have no score for the project, whose `changed_at` is newer than their `scored_at`, or whose `score_dimensions` is empty (scored before slice 17), or scored before the project's `criteria_changed_at`, are scored by the smart model in batches of 15, `REFRESH_SCORE_CONCURRENCY` (4) calls at a time, capped by `REFRESH_MAX_LLM_CALLS` (100, about 1,500 roles); the rest wait for the next run. Each wave's results are saved one batch at a time (one connection runs one query at a time). A call that fails after its retries leaves only its own batch unscored, not the run. Each reason links the role's URL.
- Each score has five parts (slice 17), each 0 to 100 with one reason: sector, location, seniority, commercial relevance (how valuable an assignment it would be) and agency demand (how likely the company is to use a search firm; low for junior or volume hiring, or "no agencies"). The overall `relevance_score` is the model's own judgement, not an average of the parts, so the 50 cutoff stays as it was and a wrong-country role still scores low. A reply with no overall reasons, or a part with no reason, is not stored, so the role is retried. The vacancy details show the parts as a "Score breakdown".
- Search roles (slice 19, `vacancies/sources/search.py`, `search_roles.py`, `dedupe.py`): after its feed, each company refreshed is searched for roles elsewhere, whatever the feed did, at most once per `SEARCH_ROLES_RECHECK_HOURS` (24, from `roles_searched_at`); `SEARCH_ROLES_ENABLED=false` turns it off (tests run with it off). One Exa search (slice 26d), a plain description of a senior advert at the company and its domain, `startPublishedDate` 30 days back, charged to the refresh run's search budget, `excludeDomains` = `BLOCKED_DOMAINS`, the company's domains and ATS hosts (Greenhouse, Lever, Ashby, Workable, Teamtailor: read directly). A result must name the company. One fast LLM call (`SearchRoleList`) keeps pages advertising one role at the company; each must quote its result (`quoted_source`). Source `search`, job ID the result's `page_key`. Status `possibly_live` when the result is dated within `SEARCH_ROLE_FRESH_DAYS` (30), else `unverified`. Exa dates most results; Tavily, used until slice 26d, returned no dates, so search roles were then all unverified. Never `verified_live`, and `last_verified_at` stays null; `last_seen_at` is set each time search returns it, and one unseen for `SEARCH_ROLE_CLOSE_DAYS` (14) closes. A failed search or LLM reply stores and closes nothing and leaves `roles_searched_at` unset. Events: `first_seen` (data `by: search`), `changed`, `reopened`, `closed`; never `verified`.
- Agency adverts: `agency_rule()` flags a result on a recruiter or search-firm domain (`RECRUITER_DOMAINS`) or saying "our client", "on behalf of a client", "recruitment agency" and similar; the LLM's `posted_by` decides only when the rule finds nothing. Agency adverts are scored at 0 by the rule filter ("Agency advert") and badged.
- A feed closes only feed roles: `manual` and `search` roles are never closed by `sync_company`.
- Dedupe (rules only), after each company's feed and search: an open search role whose normalised title (lowercase, brackets, punctuation and the company name removed) equals, or is a typo away from (`SequenceMatcher` ratio 0.92 or more), a `verified_live` role's, with a compatible location (missing, or a place word in common), gets `duplicate_of` that role; failing that, the earliest matching open search role. Cleared when the target closes. Each change writes a `changed` event with both titles and `duplicate_of_id`. Project lists, the summary and scoring skip duplicates; the company page shows them only under "All roles" as "Repeat of <title>".
- Search roles that are `possibly_live` or `unverified` and not duplicates are scoring candidates; the prompt marks them "found by web search, not confirmed live", and their advert evidence is `search`, not `ats`. The project list's `open` filter covers `verified_live`, `possibly_live` and `unverified`; `source=all|confirmed|search` filters by origin. The 20b relevant-role count still counts only `verified_live` and `possibly_live`.
- Every scored role is stored in `project_vacancies`; the list endpoint hides scores below `VACANCY_MIN_RELEVANCE_SCORE` (50) unless `min_score` asks. A rescore replaces only the score and reasons, never review_status or own_role. Roles at or above 50 also become `ats` evidence on the company, with `vacancy_id` set.
### Corrections, manual roles and history

- Consultants correct `title`, `location`, `workplace_model`, `employment_type`, `seniority` and `closes_at` with `PATCH /vacancies/{id}` (any org member); `DELETE /vacancies/{id}/corrections` resets. Corrections live in `vacancies.corrections` and overlay the feed values via `apply_corrections()` (`vacancies/corrections.py`) on every read and in scoring, but never in `sync_company`, which compares raw feed values. Refresh never writes the column, so corrections survive it, and feed changes still earn `changed` events. A correction moves `changed_at`, so projects rescore. `url` is not correctable: it is the source evidence. Sending the feed's own value drops that correction.
- `POST /projects/{id}/vacancies` (`vacancies/manual.py`) adds a role by hand: source `manual`, status `possibly_live`, never `verified_live`. The consultant sets its relevance (default 100), so it costs no LLM call; the rule filter and scoring candidates require `verified_live`, so it is never LLM-scored. Refresh never closes manual roles, and only manual roles may have their status (`possibly_live` or `closed`) changed by a consultant. A second role with the same URL at the company is refused (409).
- The project vacancy list defaults to `status=open` (verified or possibly live).
- `GET /projects/{id}/vacancies/summary` counts the open roles the default list shows (`shown`), hides below `min_score` (`below_threshold`), and the live roles at monitored companies the next refresh will score for the first time (`awaiting_score`, from `list_scoring_candidates`). The Vacancies tab shows these as a note, so an empty list explains itself.
- `GET /companies/{id}/vacancies` lists every stored role of the company, scored or not. With `project_id` (the company page opened from a project), each role also carries that project's `relevance_score`, `score_reasons` and `shown_in_project` (score at or above the threshold), shown as a Score column.
- `features/history/`: `GET /projects/{id}/history` and `GET /companies/{id}/history` read `audit_log` (entity id, or `project_id`/`company_id` in before or after), newest first, default 100, max 500; `GET /vacancies/{id}/events` reads `vacancy_events` oldest first. All carry `actor_name` (null = system). No index on the JSONB keys yet; add one if history gets slow.

- A criteria edit sets `projects.criteria_changed_at` (compared with defaults filled in, so saving unchanged criteria sets nothing), and the next refresh rescores every role scored before it. A scored role the rules now rule out is stored at 0, with "Excluded by project filter: <rule>" as its reason and every part, so default views hide it and its review status is kept. A role ruled out on its first pass is stored the same way, so it shows with low scores and is not a candidate again until it or the criteria change.

### Non-ATS careers pages: findings for slice 10

Research done in Nov 2026, before slice 10 was planned; slice 10 built the recommended scope below. It replaces the original assumption that a careers page reader (HTML plus LLM) would cover companies without a detected ATS. Read this before planning slice 10.

The five dev companies whose careers pages showed no Greenhouse, Lever or Ashby board:

| Company | Where its jobs really are | Plain HTML reader result |
| --- | --- | --- |
| Primer | Ashby board linked at character ~226,000 of the page | Fixed in `fix/ats-detect-full-page`: detection now scans the whole page instead of the first 200 KB |
| SumUp | Greenhouse board `sumup` behind a custom front end; the page itself shows no board link | Finds nothing; probing `boards-api.greenhouse.io/v1/boards/sumup/jobs` finds every role |
| Allica | Vacancy listing filled in by JavaScript; the HTML has filter controls but no entries | Finds nothing |
| Curve | No job links or job data in the HTML at all | Finds nothing |
| Token | Listings on an external Flexa page; its own page shows staff testimonials with job titles ("Risk & Compliance Analyst") | Worse than nothing: an LLM would likely report testimonials as open roles |

What this means:
- A static careers page reader with an LLM would have worked on 0 of 5, and risks false `verified_live` roles, which threatens the 90% live-accuracy target. Do not build it as the main path.
- No JobPosting JSON-LD was found on any of the five pages. It is still the one static format safe to trust, so it is a cheap, deterministic extra, not a fix.
- None of the five used a smaller ATS (Workable, Teamtailor, Personio, SmartRecruiters, Recruitee, Pinpoint) visible in their HTML or first 25 scripts; probing those APIs by slug found only an empty Workable account for SumUp.
- Agency adverts cannot appear yet: every source read today is the employer's own board. The agency flag belongs with a later source that can carry agency posts.

Recommended slice 10 scope ("ATS discovery and manual boards"):
1. **Board probing**: for a company with no detected ATS, try slugs from its domain and name (e.g. `sumup`, `allica`, `allicabank`) against the Greenhouse, Lever and Ashby public APIs using the existing parsers. Accept a board only if it clearly belongs to the company: job URLs on the company's domain, or the board's name matching the company. A guessed slug like `token` may be someone else's board. No LLM. Save the result with `set_company_ats`.
2. **Manual ATS entry**: `PATCH /companies/{id}` lets a consultant set `ats_provider` and `ats_board`, written to `audit_log`, so a board spotted by hand (Curve, Allica) is refreshed from then on.
3. **JSON-LD JobPosting reader** for careers pages, deterministic, no LLM; roles from it may be `verified_live` because they come from the employer's own page.

Deferred until real target lists show the need: an LLM careers page reader, a headless browser (Playwright) for JavaScript sites, extra ATS parsers (add one only when real targets use it), and the agency advert flag.

## 8. Slices

Upcoming slices and their grouping live in `roadmap.md`; a slice gets a row here when it starts.

| # | Branch | Scope | Done when | Status |
| --- | --- | --- | --- | --- |
| 00 | `slice/00-setup` | Move main.py into app/, config, logging, db.py, Alembic, ruff, pytest, health route | `/health` works, empty migration runs, tests pass | Done |
| 01 | `slice/01-auth` | organisations, profiles, Supabase JWT verification, current user and org | Signed-in request returns user and org | Done |
| 02 | `slice/02-projects` | projects, project_members, ProjectCriteria, CRUD, clone, audit log | Create, edit, clone via API | Done |
| 03 | `slice/03-exclusions` | exclusions table and routes | Exclusions saved and listed | Done |
| 04 | `slice/04-runs` | runs, run_events, worker, RUN_HANDLERS, SSE endpoint | Dummy run streams events to done | Done |
| 05 | `slice/05-integrations` | llm, search, companies_house, http, Phoenix tracing (tracing.py, run_trace_context) | Integrations tested with mocks; a sample LLM call appears in local Phoenix with run_id as session | Done |
| 06 | `slice/06-companies` | companies, aliases, project_companies, evidence, domain helpers | Companies upsert without duplicates | Done |
| 07 | `slice/07-discovery` | LangGraph discovery graph with progress events | Real project yields scored companies | Done |
| 08 | `slice/08-sources` | Greenhouse, Lever, Ashby parsers, ATS detection | Parsers pass fixture tests | Done |
| 09a | `slice/09a-vacancy-refresh` | vacancies, vacancy_events, refresh handler, cron, company vacancies endpoint | Two reruns, no duplicates, closed roles marked | Done |
| 09b | `slice/09b-vacancy-matching` | Seniority, rule filter, LLM relevance scoring, project_vacancies, project vacancy routes | Relevant roles scored with reasons; reruns never rescore unchanged roles | Done |
| 10 | `slice/10-ats-discovery` | Board probing, manual ATS entry, JSON-LD JobPosting reader; see "Non-ATS careers pages" in section 7 | SumUp found by probing; a manually set board refreshes; no false roles from careers pages | Done |
| 11a | `slice/11a-frontend-projects` | Next.js app, Microsoft sign-in, API client and generated types, CORS, projects list, create, edit, clone | Consultant signs in and manages projects | Done |
| 11b | `slice/11b-frontend-companies-runs` | Project tabs, companies table with fit reasons and status changes, add company, discovery and refresh runs with live progress and run history | Consultant runs discovery, watches it live and triages the companies | Done |
| 11c | `slice/11c-frontend-vacancies` | Vacancies tab, company page with evidence and manual ATS, exclusions page | Consultant uses it end to end | Done |
| 12 | `slice/12-eval-deploy` | Evaluate on good-lead examples with Phoenix experiments, deploy API, worker, cron and Phoenix | Demo of an example project | Paused |
| 13 | `slice/13-brief-defaults` | Target volume default 100, search frequency default daily, exclusion categories, `closes_at` from `validThrough` | New projects default to 100 and daily; exclusions carry a category; JSON-LD closing dates stored and shown | Done |
| 14 | `slice/14-company-lists-aliases` | CSV company import to a project with a chosen status, add and remove brand and subsidiary alias domains on the company page | A CSV list lands in a project with a summary of skipped rows; an alias domain resolves to its company | Done |
| 15 | `slice/15-history-corrections` | Vacancy timeline, project and company change history, manual vacancy add, vacancy field corrections that survive refresh | A consultant adds a role and corrects another; a refresh keeps the correction; history shows who changed what | Done |
| 16a | `slice/16a-company-enrichment` | `enrich` run filling LinkedIn URL, size, funding and operating geographies from Tavily and Companies House, each with a source; discovery queues it; company page facts with source links | A discovered or uploaded company gets sourced LinkedIn, size, funding and geographies without touching consultant values | Done |
| 16b | `slice/16b-company-website-reading` | Enrichment reads the company's own about, contact, careers, press and legal pages and sends their text to fact extraction; legal names printed on the site pass the Companies House name check | Funding, headcount, locations and company numbers come from the company's own pages where it states them | Done |
| 16 | `slice/16-scheduled-discovery` | Cron queues discovery by `search_frequency` and refresh by the new `refresh_frequency`, counted from each project's last run of the kind; project page links to new companies to review | A daily project gets a discovery and refresh each day, a weekly one each week, a manual one never; new finds are reviewed and approved from the project page | Done |
| 17 | `slice/17-vacancy-score-dimensions` | Relevance score split into sector, location, seniority, commercial relevance and agency demand, each with a score and reason; old scores refill over the next refreshes; score breakdown in vacancy details | Each scored role shows five scored parts with reasons beside its overall score | Done |
| 18a | `slice/18a-targeting-filters` | Regions, workplace, revenue, ownership, growth and competitor criteria in discovery and scoring; role title exclusions; criteria edits rescore roles | A project asking for remote roles and excluding SDR titles shows no onsite or SDR roles, including ones scored before the edit | Done |
| 18b | `slice/18b-targeting-templates` | Org-wide saved targeting templates: save a project's criteria, start a new project from one, rename and delete | A consultant saves a project as a template and starts a new project with its criteria filled in | Done |
| 20b | `slice/20b-project-signals` | Project "Signals" tab: news at the project's companies, newest first, with each company's relevant open role count; filters for period, kind and "No relevant roles only" | A consultant sees which companies raised, expanded or changed leadership and which have no relevant role open yet | Done |
| 19 | `slice/19-search-role-discovery` | Roles found through a daily per-company Tavily search as `possibly_live` or `unverified`, never `verified_live`; agency adverts flagged; deduped against ATS roles with `duplicate_of`; closed after 14 days unseen; scored and shown with badges | A role only on a job board shows as a search role with its status and source, and one also on the ATS is hidden as its duplicate | Done |
| 21 | `slice/21-activity-page` | Worker heartbeat; `GET /activity` with the org's queued and running runs, failures from the last 7 days, last cron run and each active project's next discovery and refresh due time; /activity page linking each run to its project log; the worker checks schedules every 5 minutes and the page has "Run schedule check now" | The page shows a queued run with a no-worker warning, then the worker online and the run moving; due times match what gets queued; the button queues the org's due runs | Done |
| 22 | `slice/22-schedules` | Org default schedule (`org_settings`, admin edits at /settings); project frequency and run time take a value or `default`; refresh every 4 or 12 hours; due counted from UK-time slots, shared by the scheduler and the Activity page | An admin sets refresh every 4 hours from a time and the worker queues it within 5 minutes of each slot; a project with its own time or manual follows that instead | Done |
| 23 | `slice/23-schedules-switch-cancel` | `SCHEDULES_ENABLED` switch with a UI badge, banner and paused due times; `cancelled` run status; cancel one queued run or all of an org's queued runs (admin) | With schedules off the worker queues nothing and the UI says so; a consultant cancels a queued run and it isn't queued again until its next slot | Done |
| 24 | `slice/24-company-refresh` | Per-company refresh frequency (every 2, 4 or 12 hours, or daily) on the org's run time; the scheduler refreshes just that company and scores every monitoring project; project refreshes skip companies up to date by their own schedule | A company set to every 2 hours is queued and refreshed on its own slots, and a project refresh shows it up to date | Done |
| 25a | `slice/25a-teamtailor-source` | Teamtailor source from the public `/jobs.rss` feed; detected from Teamtailor careers pages and `<slug>.teamtailor.com` links, probed by slug, ownership checked | Sokin's careers page is detected as Teamtailor and its live roles are stored as `verified_live` | Done |
| 25b | `slice/25b-workable-source` | Workable source from the public widget endpoint, one job per shortcode; detected from `apply.workable.com` and `<slug>.workable.com` links, probed by slug, owned when the account's website is the company's | Yapily and Plum's live roles are stored as `verified_live`; the smart-home `plum` account is rejected | Done |
| 20 | `slice/20-news-signals` | `company_signals` from a weekly `signals` run over Tavily news, anchored and quote-checked; signals on the company page and each vacancy, and in scoring | A monitored company's funding or expansion news shows as a dated, linked signal on its page and its roles, and a role's agency-demand reason can cite it | Done |
| 26a | `slice/26a-exa-foundation` | `integrations/exa/` (client, websets, imports, search), Exa settings, `exa_calls` cost table, tracing that nests outside LangGraph, Exa fixtures and tests | Exa calls are tested on fixtures and traced; costs can be recorded per org; nothing users see changes | Done |
| 26b | `slice/26b-exa-discovery` | Discovery as a plain handler on one Exa webset per project: plan, exclude import, live progress, gates (whole-word keywords, final-domain dedupe with redirect aliases, name duplicates), conflict flags as review flags, scoring, save with sources; $3 per run and $15 a month caps enforced while a search runs; Needs review badge; LangGraph removed | A baseline clone's discovery saves sourced companies with no duplicate domains, flags Exa's contradictions, and stops at the caps | Done |
| 26c | `slice/26c-exa-enrichment` | Enrichment without Tavily: website and Companies House as before, Exa facts for companies Exa has not seen via an import-based webset, Companies House match by name and registered address, HQ filled, list upload queues enrichment | An uploaded list gets sourced size, funding, HQ and geographies from Exa and the company sites, with conflicts flagged and no Tavily calls | Done |
| 26d | `slice/26d-exa-search` | News signals and search roles on Exa search (dated news, excluded domains), funding cross-check flag, per-run search budget, Tavily code, settings and fixtures removed | Signals and search roles run on Exa with dates and stay within the caps; no Tavily left | Done |
| 26e | `slice/26e-exa-schedules-cost` | Scheduled discovery as appended Exa searches of 20; org default discovery weekly; org monthly Exa cap in Settings; Activity "Exa spend" card; targeting preview before spending | Spend is visible per org and capped at the admin's figure; a consultant previews the criteria and sample companies before a run | Done |
| 26f | `slice/26f-exa-research` | "Research this company": one Exa Agent run saved as research notes with sources, never as company facts | A consultant reads sourced research on a target company from its page | Done |
| 27a | `slice/27a-demo-seed` | Fictional demo dataset, seed CLI and `organisations.is_demo` | A demo org shows every page with fictional data | Done |
| 27b | `slice/27b-demo-replay` | `DEMO_MODE=replay`: HTTP and LLM answered from the demo dataset for refresh, news and research; other runs refused; demo banner | A hosted demo runs jobs, news and research checks at no cost | Done |
