# Hiring Radar backend

FastAPI API, worker and cron for Hiring Radar. Architecture and conventions live in [../docs/PLAN.md](../docs/PLAN.md).

## Setup

```bash
uv sync
cp .env.example .env   # fill in Supabase connection strings
uv run alembic upgrade head
```

## Commands (run from backend/)

- API: `uv run fastapi dev app/main.py` (health check at http://localhost:8000/health, DB check at `/health/db`)
- New migration: `uv run alembic revision --autogenerate -m "message"`, read and fix it, then `uv run alembic upgrade head`
- Worker: `uv run python -m app.worker`
- Cron: `uv run python -m app.cron` queues a `refresh` run for every active project with monitored companies. Schedule it once a day; the worker does the fetching.
- Phoenix (traces UI at http://localhost:6006): `uvx --from arize-phoenix phoenix serve`
- Tests: `uv run pytest`
- Lint and format: `uv run ruff check . && uv run ruff format .`

## Auth setup

Consultants sign in with Microsoft through Supabase Auth. The API only verifies the Supabase access token (ES256, checked against the project's public JWKS keys) and looks up the caller's profile.

1. In Azure, register a single-tenant app (your tenant only) and add the Supabase callback URL shown under Supabase > Authentication > Providers > Azure.
2. Enable the Azure provider in Supabase with the app's client id, secret and tenant URL.
3. Set `SUPABASE_URL=https://<ref>.supabase.co` in `.env`.
4. Create the organisation, then add each person after their first sign-in:

```bash
uv run python -m app.features.accounts.seed create-org "Demo Search Partners"
uv run python -m app.features.accounts.seed add-user --org-id <org id> \
    --email person@example.com --name "Full Name" --role admin
```

`GET /me` with `Authorization: Bearer <access token>` returns the user and org. No token or a bad token gives 401; a signed-in user without a profile gets 403.

Protected routes take `user: Annotated[CurrentUser, Depends(get_current_user)]` from `app/auth.py` and filter every query by `user.org_id`.

## Demo data

A fictional org for screenshots and the hosted demo: 3 projects, 21 companies on reserved `.example` domains, their roles, news signals, a research note and run history. People appear by role only. A profile belongs to one org, so sign in to the demo with a separate Supabase user.

```bash
uv run python -m app.features.demo.seed create            # prints the new org id
uv run python -m app.features.accounts.seed add-user --org-id <org id> \
    --email demo@example.com --name "Demo User" --role admin
uv run python -m app.features.demo.seed load --org-id <org id>
```

`load` replaces all of the org's data, so run it again to reset. It refuses any org not made by `create` (`organisations.is_demo`). Dates are relative to the day you load, so the demo looks current. The dataset is `app/features/demo/data.json`.

### Demo mode

Set `DEMO_MODE=replay` and the API and worker answer every outbound call from the same dataset: no network, no Exa, OpenAI or Companies House keys, and no cost. The app shows a "Demo mode" banner.

- Check jobs: each project's refresh finds one new role and Northwind Pay closes one; scoring replays the recorded scores.
- Check news: four companies get a new article and signal.
- Research this company: full notes on Northwind Pay and Gridspring, a short "no recorded research" note elsewhere.
- Find companies, its preview, enrichment and `llm_demo` are refused for now (slice 27c adds discovery).

A request the replay does not know gets a 404 and a `demo replay miss` warning; it never reaches the network.

### Hosting the demo

Free tiers only: Supabase for the database and sign-in, Render for the API and worker (one container, `start-demo.sh`), Vercel for the frontend. No OpenAI, Exa or Companies House keys.

1. Create a Supabase project for the demo only, never the one with real data. From your machine, with its connection strings in the environment: `uv run alembic upgrade head`, then `demo.seed create`, `add-user` and `load` as above. Add the demo user under Authentication > Users first.
2. On Render, create a Blueprint from the repo; `render.yaml` describes the service. Set `DATABASE_URL` (the pooler URL), `DATABASE_URL_DIRECT` (the session pooler URL), `SUPABASE_URL` and `CORS_ORIGINS` (for example `["https://hiring-radar.vercel.app"]`). The free plan sleeps after 15 idle minutes, so the first request takes about a minute.
3. On Vercel, import the repo with `frontend` as the root directory and set `NEXT_PUBLIC_API_URL` (the Render URL), `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `NEXT_PUBLIC_DEMO_EMAIL` and `NEXT_PUBLIC_DEMO_PASSWORD`. The login page then shows "Try the demo".
4. For the nightly reset (`.github/workflows/demo-reset.yml`), add the repository secrets `DEMO_DATABASE_URL` (the pooler URL), `DEMO_DATABASE_URL_DIRECT` (the session pooler URL; without it the workflow skips migrations), `DEMO_SUPABASE_URL`, `DEMO_SUPABASE_SECRET_KEY`, `DEMO_ORG_ID`, `DEMO_USER_ID` and `DEMO_PASSWORD`. Without them the workflow does nothing. The workflow applies new migrations before reloading the data, so after a sync, run it by hand (`gh workflow run demo-reset.yml`) instead of migrating from your machine.

The demo password is public by design: the data is fictional and the reset puts back both the data and the password every night.

## Integrations and tracing

`app/integrations/` holds the outbound calls: `llm.py` (`get_llm("fast" | "smart")` and `call_llm()`, the only place `ChatOpenAI` is created), `exa/` (Websets, imports, search and the research agent), `companies_house.py` (`search_companies()`, `get_company()`) and `http.py` (the shared client with timeouts, user agent and retries). Set `OPENAI_API_KEY`, `EXA_API_KEY` and `COMPANIES_HOUSE_API_KEY` in `.env`; each integration raises a clear error if its key is missing. With `DEMO_MODE=replay` none are needed (see Demo mode above).

`app/tracing.py` sends every LLM call and integration span to Phoenix. The worker wraps each run in `run_trace_context()`, so a run's traces share `session_id = run_id`. If Phoenix is down the app keeps working and logs a warning; set `PHOENIX_ENABLED=false` to turn tracing off.

To check the setup end to end, start Phoenix, the API and the worker, then queue an `llm_demo` run (`POST /runs` with `{"project_id": "...", "kind": "llm_demo"}`). The run makes one LLM call and shows in Phoenix under the run id as session.
