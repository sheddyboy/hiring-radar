# Hiring Radar

[![CI](https://github.com/sheddyboy/hiring-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/sheddyboy/hiring-radar/actions/workflows/ci.yml) [![MIT licence](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

**Finds the companies an executive search firm should be talking to, and tells it the moment they start hiring senior people.**

**[Try the live demo](https://hiring-radar-eosin.vercel.app)**: one click, fictional data, nothing charged. The demo's server sleeps when idle, so the first load can take about a minute.

![Refreshing vacancies live: the run reads each jobs board, finds a new role and scores it](docs/images/check-jobs.gif)

Hiring Radar started as a prototype for a UK executive search firm and is now developed independently as a portfolio project. Everything shown here runs on fictional demo data.

## The problem

In executive search, new business starts with knowing which companies are about to hire a CFO, a VP Engineering or a Chief Revenue Officer. Consultants were finding those leads by asking ChatGPT for lists of companies. The lists came back unsourced, often out of date, with duplicates and no sense of which leads mattered, and nothing remembered what had been found the week before.

Hiring Radar replaces that routine with a system that:

- knows each project's brief (sectors, locations, stage, size, target roles) and remembers every company already found;
- excludes existing clients, live assignments and do-not-contact companies;
- backs every fact and score with a source link;
- confirms that a role is live from the employer's own jobs board, never from a search result;
- explains every score, and keeps monitoring daily.

## What it does

**1. Project targeting.** A consultant describes the market: sectors, locations, funding stage, company size, target roles. A preview shows what discovery would find and what it would cost before anything is spent.

![A project's targeting criteria](docs/images/targeting.png)

**2. Company discovery.** Exa Websets search for matching companies. Each candidate then goes through our own checks: exclusions, duplicate detection across domains and names, Companies House matching, and conflict flags where Exa contradicts itself. Survivors are scored for fit, with reasons and evidence.

![A project's companies with fit scores, reasons and a review flag](docs/images/companies.png)

**3. Live vacancy monitoring.** For every monitored company, Hiring Radar finds its jobs board (Greenhouse, Lever, Ashby, Teamtailor, Workable or the careers page itself), reads its roles and scores each one against the brief on sector, location, seniority, commercial value and how likely the company is to use a search firm. It also watches news for funding, expansion and leadership changes, which raise the scores of a company's roles.

![Open roles scored against the brief, with review status and the firm's own roles marked](docs/images/roles.png)

Every score is explained: five parts, each with a reason, plus the source and the company's hiring signals.

![A role's score breakdown with its source and hiring signals](docs/images/score.png)

**Company view.** Sourced facts, open roles, news signals, and on request a research note from Exa's research agent.

![A company page with sourced facts and news signals](docs/images/company.png)

![A research note from Exa's research agent, every item with its source](docs/images/research.png)

## How it works

```mermaid
flowchart TD
    FE["Next.js frontend"] -->|"JWT"| API["FastAPI"]
    FE -->|"sign in"| SA["Supabase Auth"]
    API --> DB[("Postgres: runs queue, run events, companies, roles, evidence, costs")]
    API -->|"live progress (SSE)"| FE
    W["Worker and scheduler"] -->|"claim runs, write events"| DB
    W --> DISC["Discovery"]
    W --> ENR["Enrichment"]
    W --> REF["Jobs refresh"]
    W --> SIG["News signals"]
    W --> RES["Company research"]
    DISC --> EXA["Exa Websets and Search"]
    ENR --> EXA
    SIG --> EXA
    RES --> AGENT["Exa research agent"]
    ENR --> CH["Companies House"]
    REF --> ATS["ATS feeds and careers pages"]
    DISC --> LLM["OpenAI"]
    REF --> LLM
    SIG --> LLM
    W -->|"traces"| PHX["Arize Phoenix"]
```

- **Two processes, one codebase.** A FastAPI app and a worker. Background work is a row in a `runs` table that the worker claims with `FOR UPDATE SKIP LOCKED`: no Redis, no broker, and every run's status is visible in the database.
- **Live progress.** The worker writes run events; the API streams them to the browser over Server-Sent Events, so a consultant watches discovery or a refresh happen.
- **Plain pipelines.** Each run is a plain async function in a straight line, with every LLM call going through one `call_llm()` that validates structured output. No agent framework: the search loop belongs to Exa, and the rest is code we can test.
- **Scheduling.** The worker queues due discovery and refresh runs itself, per project and per company, at the time each org chooses.

## The Exa rebuild

The first version discovered companies with Tavily web search plus OpenAI. Before replacing it, I ran a head-to-head spike on the same brief (UK healthtech scale-ups, Series A to C, 50 to 500 staff):

| | Tavily + OpenAI | Exa Webset |
| --- | --- | --- |
| Distinct companies (asked for 30) | 19, plus duplicates under other domains | 27 |
| Blind spot check, 8 random companies each | 3 pass | 5 pass |
| HQ / stage / size filled | 68% / 23% / 27% | 100% / 100% / 100% |
| Calls | 8 runs | 1 Webset |
| Cost | 86 Tavily credits and about 179k tokens | $1.12, about $0.04 per company |

Exa won clearly, but the spike also showed what not to trust. Webset criteria only check Exa's own company profile, Exa sometimes contradicts itself (a criterion passes while its own enrichment says otherwise), and it occasionally invents a funding round. So the rebuild, six slices end to end, made Exa the search and our own checks the source of truth:

- whole-word exclusion keywords ("pharma" no longer excludes an online pharmacy);
- duplicates caught on the final domain after redirects, and on normalised names;
- facts dropped when every reference is a blocked source (LinkedIn, licensed funding databases, people-data brokers);
- **conflict flags**: when Exa's checks and enrichments disagree on funding stage, round date, HQ, size or ownership, the field stays blank and the company is flagged for a consultant to review, with both sides and their sources.

## Trust and verification

- **"Verified live" means the employer said so.** A role is only marked verified live when it comes from the company's own ATS feed or careers page. Roles found by web search are shown, scored and badged as unconfirmed until the employer's board lists them.
- **Evidence everywhere.** Every company fact, fit reason, role score and news signal links to the page it came from.
- **Agency adverts** ("our client is looking for...") are detected by recruiter domains and wording first, then the model's reading, and kept out of the scores.
- **Rules before the model.** Roles below the project's seniority, excluded titles and agency adverts are scored 0 by rules without an LLM call, which keeps results explainable and cheap.

## Cost controls

Search APIs bill per result, so spend is designed in rather than watched afterwards.

- **Caps.** Each run has a budget ($3 by default) and each org a monthly cap ($15 by default, set in Settings). Runs stop before Exa when the month's spend plus the next call would pass it.
- **A ledger.** Every Exa call writes a row in `exa_calls` with an estimate first, replaced by Exa's own reported cost when it arrives, plus the units behind it, so the estimates can be refitted. The Activity page shows the month's spend against the cap.
- **Preview first.** The targeting preview runs a small sample search and shows the expected cost before a full discovery.
- **Sensible defaults.** Discovery runs weekly, not daily, and scheduled runs append small batches to an existing Webset instead of starting over. Companies already checked recently are skipped.

![Activity page with the month's Exa spend against the cap](docs/images/activity.png)

## Observability

Every run is traced in [Arize Phoenix](https://phoenix.arize.com/) through OpenTelemetry: one session per run, a span per company with its verdicts and counts, a tool span per external call (Exa, ATS feeds, Companies House) and an LLM span per model call. Prompts and replies go to Phoenix, never to the application logs, and logs never hold secrets or contact details. When a score looks wrong, the trace shows exactly what the model saw.

## Data and privacy

- **Roles, not people.** Targeting is at role level ("VP Sales EMEA"). Research notes and news signals describe people by role only; the research schema has no name field at all, so a name the model adds is dropped when the output is read.
- **No LinkedIn scraping or automation**, and LinkedIn is never used as a source.
- **Multi-tenant by design.** Every tenant table carries `org_id`, every query filters by it, and row-level security is enabled on every table.

## Demo mode

The demo runs with `DEMO_MODE=replay`: every outbound HTTP and LLM call is answered from the fictional demo dataset, so checking jobs, checking news and researching a company all work without network access, API keys or cost. The replayed job feeds are generated in each ATS's own format and read back through the real parsers, so the demo exercises the same code as production. Demo workers only touch demo orgs, so a demo and a real org can share one database safely.

## Engineering

- **Python 3.13, FastAPI, SQLAlchemy 2.0 async Core** (tables and query functions, no ORM classes), Alembic, Postgres on Supabase.
- **Next.js 16** App Router, TypeScript, Tailwind, shadcn/ui and TanStack Query; API types generated from the OpenAPI schema.
- **OpenAI** for structured extraction and scoring, **Exa** for search, enrichment and research, **Arize Phoenix** for tracing.
- **Feature folders, plain functions.** Each feature owns its tables, queries, routes and logic; a new job source is one file and a new background job is one function. No classes beyond data shapes.
- **Tests without the network.** 919 backend tests and 49 frontend tests. Outbound HTTP fails in tests unless a test installs recorded fixtures, so nothing ever calls a real API.
- **Built in slices.** Each slice had an agreed plan, its own branch and a reviewed pull request (over 70 merged), with decisions recorded in [docs/PLAN.md](docs/PLAN.md) and per-slice notes in [docs/slices/](docs/slices/).

## Running it locally

You need Python 3.13 with [uv](https://docs.astral.sh/uv/), Node with pnpm, and a Postgres database (Supabase free tier works).

- Backend setup, the worker, migrations and the demo data: [backend/README.md](backend/README.md)
- Frontend setup: [frontend/README.md](frontend/README.md)
- Hosting your own free demo: [backend/README.md, Hosting the demo](backend/README.md#hosting-the-demo)

To try it without any API keys, load the demo data and start the API and worker with `DEMO_MODE=replay`.

## What's next

The current release covers targeting, discovery and live vacancy monitoring. Next on the roadmap, all built with free or pay-as-you-go tools:

- hiring-manager identification at role level, with people search behind a switch and tested on fictional data only;
- outreach drafts led by a relevant candidate profile, with an approval queue and sandboxed sending;
- reply classification, follow-up tasks and stop rules;
- proposal drafting with PDF export.
