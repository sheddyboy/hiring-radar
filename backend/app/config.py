from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["local", "production"] = "local"
    # "replay" answers every outbound HTTP and LLM call from the demo dataset
    # (features/demo/replay_*.py): no network, no keys, no cost.
    demo_mode: Literal["off", "replay"] = "off"
    # In replay, send the LLM nodes in demo/limits.LIVE_LLM_NODES to OpenAI for
    # real (fictional data, needs OPENAI_API_KEY); HTTP and other nodes replay.
    demo_live_llm: bool = False
    # In replay, how often a run polls a replayed Exa search (slice 27c). Each
    # poll moves it on, so this sets how fast "found N" grows on screen.
    demo_poll_seconds: float = 2.0
    # Person-level features (contacts). Work only when this is on AND the org
    # is a demo org, so a real org never stores a person (slice 29).
    people_features_enabled: bool = False
    # Where contacts come from; "fake" serves fictional people on .example
    # domains only.
    contact_provider: Literal["fake"] = "fake"
    # Outreach email (slice 32). integrations/mail.py only ever connects to
    # this machine and only sends to .example addresses, whatever these say;
    # locally that is Mailpit (SMTP 1025, inbox http://localhost:8025).
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_timeout_seconds: float = 10.0
    outreach_from: str = "outreach@hiringradar.example"
    log_level: str = "INFO"
    # App connection: asyncpg via the Supabase pooler.
    database_url: str
    # Alembic connection: Supabase direct connection.
    database_url_direct: str
    # Supabase project URL, e.g. https://<ref>.supabase.co. Used for JWT checks.
    supabase_url: str
    # Browser origins allowed to call the API (the Next.js frontend). As an env
    # var this is a JSON list, e.g. CORS_ORIGINS='["https://app.example.com"]'.
    cors_origins: list[str] = ["http://localhost:3000"]
    # Worker sleep between empty queue checks, and SSE poll interval for run events.
    worker_poll_seconds: float = 2.0
    # How often a worker records it is alive; the Activity page treats a worker
    # unseen for three beats as gone.
    worker_heartbeat_seconds: float = 15.0
    # How often each worker queues due scheduled runs (app.cron.queue_due); 0 is off.
    schedule_check_seconds: float = 300.0
    # False stops the worker queuing scheduled runs, e.g. in dev to save LLM and
    # search calls. Runs people start, and the Activity page's schedule check,
    # still work. The UI shows that schedules are off.
    schedules_enabled: bool = True
    # How often each worker applies the follow-up stop rules to open tasks
    # (tasks/stops.sweep); 0 is off. No external calls, so it runs even when
    # schedules are off.
    stop_check_seconds: float = 60.0
    sse_poll_seconds: float = 1.0

    # OpenAI. Keys are optional so the API runs without them; integrations fail
    # with a clear error when a missing key is needed.
    openai_api_key: SecretStr | None = None
    openai_model_fast: str = "gpt-5.6-luna"
    openai_model_smart: str = "gpt-5.6-sol"
    openai_timeout_seconds: float = 60.0
    openai_max_retries: int = 2

    # Company registry.
    companies_house_api_key: SecretStr | None = None

    # Exa (Websets, Search). Webset searches take minutes, so runs poll them.
    exa_api_key: SecretStr | None = None
    exa_base_url: str = "https://api.exa.ai"
    exa_timeout_seconds: float = 60.0
    exa_poll_seconds: float = 10.0
    # How long a search may run once Exa starts it, and how long it may wait
    # in Exa's queue first (the account runs one Websets operation at a time).
    exa_max_wait_seconds: float = 1800.0
    exa_queue_wait_seconds: float = 1800.0
    # Estimates, since Exa reports a search's cost only when it finishes. A
    # running search's cost is estimated from its progress on every poll and
    # it is cancelled at the caps. Checked against 8 searches (22 Nov 2026,
    # 8 enrichments): Exa charged $0.049 to $0.0705 per company found, and
    # analysed companies were usually free, except one search that cost $0.42
    # for 1 found of 2,078 analysed, which the per-analysed figure covers.
    # The estimate was at or above Exa's figure in all 8, as a stop rule
    # needs. exa_calls.units keeps Exa's split (cost_agent_compute,
    # cost_search) for the next refit.
    exa_cost_per_item_estimate: float = 0.07
    exa_cost_per_analyzed_estimate: float = 0.0002
    exa_cost_per_search_estimate: float = 0.01
    # Spend caps: the count asked for, and a live stop while a search runs.
    exa_run_budget_dollars: float = 3.0
    exa_monthly_budget_dollars: float = 15.0
    exa_discovery_max_count: int = 50
    # A scheduled discovery run asks for at most this many companies, appended
    # to the project's webset.
    exa_scheduled_count: int = 20
    # A funding criterion that passed with a round older than this is a conflict.
    exa_funding_recent_years: int = 3
    # Effort of a "Research this company" Agent run: a fixed price per run
    # (medium $0.10, high $0.50; integrations/exa/agent.EFFORT_PRICES).
    exa_agent_effort: Literal["minimal", "low", "medium", "high", "xhigh"] = "medium"

    # Outbound HTTP.
    http_timeout_seconds: float = 20.0
    # Total time, retries included, for a "does it exist?" check such as a
    # homepage load or an ATS probe. A slow answer counts as no.
    http_check_seconds: float = 10.0
    http_user_agent: str = "HiringRadarBot/0.1"

    # Companies scoring below this are not saved to the project.
    discovery_min_fit_score: int = 50
    # LLM cap for one run's fit scoring: batches of 10 companies.
    discovery_score_batches: int = 10

    # Company enrichment run limits. Companies enriched within the retry window
    # are skipped unless named in the run payload.
    enrich_max_companies: int = 100
    enrich_concurrency: int = 5
    enrich_retry_days: int = 30
    enrich_max_pages: int = 5
    enrich_page_chars: int = 3000

    # News signals run limits. Companies checked within the recheck window are
    # skipped unless named in the run payload; older articles are ignored.
    # Vacancies show their company's signals from the last signals_recent_days.
    signals_max_companies: int = 100
    signals_concurrency: int = 5
    signals_recheck_days: int = 6
    signals_results_per_query: int = 10
    signals_max_age_days: int = 365
    signals_recent_days: int = 90

    # Roles found through search (slice 19): searched at most once per
    # recheck window per company; dated results this fresh are possibly live,
    # the rest unverified; roles unseen this long are closed.
    search_roles_enabled: bool = True
    search_roles_recheck_hours: int = 24
    search_roles_results: int = 10
    search_role_fresh_days: int = 30
    # Search results dated before this are dropped; undated ones are kept as
    # unverified, since a company's own job page is often undated (Sunsave's
    # Finance Director on Welcome to the Jungle, 25 Nov review).
    search_role_max_age_days: int = 60
    search_role_close_days: int = 14

    # Vacancy refresh. Scoring stops at the call cap; the rest wait for a later
    # run. Calls run a few at a time. Roles below the minimum score are kept but
    # hidden by default.
    refresh_max_llm_calls: int = 100
    refresh_score_concurrency: int = 4
    vacancy_min_relevance_score: int = 50

    # Arize Phoenix tracing.
    phoenix_enabled: bool = True
    phoenix_collector_endpoint: str = "http://localhost:6006"
    phoenix_project_name: str = "hiring-radar-dev"
    phoenix_api_key: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
