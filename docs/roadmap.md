# Roadmap

Upcoming slices, grouped by when they can start. Each slice lists the `coverage.md` IDs it closes. When a slice starts, add its row to the slice table in `PLAN.md` section 8 and create `slices/<id>.md` from the template.

Work top to bottom unless priorities change.

## Current focus: stages 4 to 11 (agreed 23 Nov 2026)

Build the rest of the flow so the whole journey can be demoed from a laptop and recorded on the demo org "Demo Search Partners". One branch each, in order; each slice's plan is approved before code, adds fictional data to `features/demo/data.json` and a scene to `demo-video.md`.

Everything from stage 4 hangs off an **opportunity**: a project pursuing a company, through a vacancy or a signal. Later slices add a card to the opportunity page and kinds to its timeline.

Rules: no paid enterprise accounts; no real people's data stored or shown (people features off by default, fictional fixtures only, shown only in the demo org); outreach only to a local Mailpit; no LinkedIn or WhatsApp automation. None of these slices call Exa.

LLM in the video: the replay setup with `DEMO_LIVE_LLM=true`, which sends the generative nodes listed in `demo/limits.LIVE_LLM_NODES` to OpenAI on fictional data while HTTP and the older nodes still replay. Each slice also adds a replay reply, so replay with no key keeps working.

| # | Branch | Scope | Closes | LLM in video | Status |
| --- | --- | --- | --- | --- | --- |
| 28 | `slice/28-opportunities-hiring-manager` | `opportunities` and `opportunity_events`; "Pursue" on a vacancy and on a Signals row; `hiring_manager` run (fast LLM, role only); override; Pipeline tab and opportunity page; `DEMO_LIVE_LLM` | S4.01 to S4.04 | Live | Done |
| 29 | `slice/29-contacts-fake-provider` | `PEOPLE_FEATURES_ENABLED` (off), `integrations/contacts/` with `PROVIDERS` and a fake provider over fictional people, `contacts` table, "Find contact" card, exclusion check, trace hiding | S4.05, S5.01 to S5.04 | None | Done |
| 30 | `slice/30-candidate-pool` | `candidates` table, /candidates page (add, edit, archive), best candidate per opportunity with reasons | S6.01, S6.02 | Live | Done |
| 31 | `slice/31-outreach-drafts` | `outreach_messages` (status `draft`), drafting run, editor card, fact check against what we hold | S6.03, S6.04 | Live | Done |
| 32 | `slice/32-approval-mailpit` | Statuses `pending`, `approved`, `rejected`, `sent`; /outreach queue page; stdlib SMTP to localhost only, `.example` recipients only; Mailpit setup | S7.01 to S7.03 | None | Done |
| 33 | `slice/33-follow-ups-stop-rules` | `tasks` table and page, follow-up schedule after a send, stop rules, follow-up drafts through the queue | S8.01 to S8.03 | Live (draft) | Done |
| 34 | `slice/34-reply-classification` | Paste a reply, classify run, stage change, stop rules (call `tasks/stops.apply_stops`; an out-of-office reply pauses rather than stops, see `slices/33.md`), override | S9.01 to S9.03 | Live | Done |
| 35 | `slice/35-call-notes` | Upload or paste notes (read as text in the browser), summary run | S10.01, S10.02 | Live | Paused |
| 36 | `slice/36-proposal-pdf` | Standard terms in Settings, proposal run and editor, PDF export with `fpdf2` | S11.01, S11.02 | Live | Paused |
| 37 | `slice/37-signed-terms` | Upload a signed PDF (5 MB cap, stored in Postgres), opportunity won, download | S11.03 | None | Paused |
| 38 | `docs/demo-video-run` | Full dry run of `demo-video.md` on a freshly loaded demo org, fixes only | | Live | Done |

Paused 25 Nov 2026 (the user's call): slices 35 to 37. The demo story ends at scene 7, a booked meeting; to show a deal closing, set the stage to Won on camera. Slice 36 (proposal PDF) is the candidate if a stronger final shot is wanted later, built without call notes. Slice 37 is not needed for the demo.

## Later, optional

| # | Branch | Scope | Status |
| --- | --- | --- | --- |
| 27c | `slice/27c-demo-discovery` | Replay for discovery, its preview and enrichment (Exa webset, items and enrichments for new fictional companies), so the demo starts from a blank project; live servers refuse demo-org runs | Done |

## Previous focus: portfolio, phase A (agreed 22 Nov 2026, done)

The project is now a public portfolio piece, Hiring Radar. One branch each, in order.

| # | Branch | Scope | Closes | Status |
| --- | --- | --- | --- | --- |
| 1 | `refactor/hiring-radar-rebrand` | Rebrand, neutral prompts and labels, `own_role` column | | Done |
| 2 | `fix/roles-only-people` | Research notes and signals store roles, never people's names | | Done |
| 27a | `slice/27a-demo-seed` | Fictional demo dataset and seed CLI, `organisations.is_demo` | | Done |
| 27b | `slice/27b-demo-replay` | `DEMO_MODE=replay` for refresh, news and research, answered from the demo dataset; other runs refused; demo banner | | Done |
| 4 | `docs/readme-case-study` | README as a case study with screenshots and a GIF | | Done |
| 5 | `feat/public-release` | Fresh public repo and free-tier demo hosting (ask before anything public): scrub, MIT licence, CI, Docker and Render files, Try the demo, nightly reset. Left as it is from 23 Nov 2026; sync only when asked | | Done |

## Previous focus: Exa rebuild (agreed 21 Nov 2026, done)

Exa replaces Tavily completely; the design is in `exa-design.md`, the evidence in `spikes/exa.md`. Work these in order, one branch each off an up-to-date main, starting the next only after the previous one merges. Each leaves the app runnable and still needs its plan approved before code.

| # | Branch | Scope | Closes | Status |
| --- | --- | --- | --- | --- |
| 26a | `slice/26a-exa-foundation` | `integrations/exa/` (client, websets, imports, search), settings, `exa_calls` cost table, tracing fix outside LangGraph, Exa fixtures and tests; a cheap live check of `append` and `exclude` | Groundwork | Done |
| 26b | `slice/26b-exa-discovery` | Discovery as a plain handler on one webset per project: plan, exclude import, live progress, gates (whole-word keywords, final-domain dedupe with redirect aliases, name duplicates), conflict flags saved as review flags with the field left blank, scoring, per-run ($3) and monthly ($15) caps; LangGraph removed | S2.01, S2.04, S2.05, S2.09 (rebuilt) | Done |
| 26c | `slice/26c-exa-enrichment` | Enrich run on an Exa import; Companies House search by name and registered address; list upload queues enrichment; Tavily out of enrichment | S1.17, S2.01, S2.03, S2.06 (rebuilt) | Done |
| 26d | `slice/26d-exa-search` | Signals and search roles on Exa search; funding cross-check flag; Tavily code, settings and fixtures removed | S2.06, S3.05, S3.06 (rebuilt) | Done |
| 26e | `slice/26e-exa-schedules-cost` | Scheduled discovery as appended searches of 20; org default discovery weekly; monthly cap in Settings; Activity "Exa spend" card; targeting preview | S1.11, S2.11 (rebuilt) | Done |
| 26f | `slice/26f-exa-research` | Optional: "Research this company" via the Exa Agent API, saved as research notes with sources | | Done |

## Previous focus (agreed 9 Nov 2026, done)

Worked in order, one branch each.

| # | Branch | Scope | Why this order | Status |
| --- | --- | --- | --- | --- |
| 1 | `slice/25a-teamtailor-source` | Teamtailor source from `<careers host>/jobs.rss`, Teamtailor site detection, Sokin fixtures (see "Teamtailor source" below) | Easiest: feed already checked and carries every field; sets the pattern for platforms on the company's own careers domain | Done |
| 2 | `slice/25b-workable-source` | Workable source from its public per-account feed, `apply.workable.com` detection, Yapily and Plum fixtures | Same pattern as 25a; confirm the feed against Yapily and Plum while planning | Done |
| 3 | `fix/refresh-scoring-budget` | First refresh left 102 of 402 roles unscored at `REFRESH_MAX_LLM_CALLS` 20 (see follow-ups below) | Tuned against the real role volume 25a and 25b bring in | Done |
| 4 | `slice/24-company-refresh` | Slice 24 (Internal tooling below) | Independent; builds on slices 22 and 23 while fresh | Done |
| 5 | `slice/20-news-signals` | Slice 20 (Group C below), news part via Tavily news search first; Crunchbase still blocked on licence | Contained, reuses search, no risk to live accuracy | Done |
| 5b | `slice/20b-project-signals` | Slice 20b (Group C below): the project Signals tab | Finishes the BD view slice 20 left out; reads stored signals only | Done |
| 6 | `slice/19-search-role-discovery` | Slice 19 (Group C below) | Hardest and riskiest for the 90% live target; dedupe needs the most sources in place first | Done |

## Group A: start now

Small, uses data and sources we already have, needs no outside input.

| Slice | Branch | Scope | Closes | Status |
| --- | --- | --- | --- | --- |
| 13 | `slice/13-brief-defaults` | Target volume default 100, search frequency default daily, store `closes_at` from `validThrough`, exclusion categories (client, live assignment, do-not-contact, restricted) | S1.10, S1.11 (default only), S1.14, S3.08 | Done |
| 14 | `slice/14-company-lists-aliases` | CSV company upload to a project, alias management (add/remove brand and subsidiary domains on a company page) | S1.17, S2.10 | Done |
| 15 | `slice/15-history-corrections` | Vacancy timeline from `vacancy_events`, change trail from `audit_log`, manual vacancy add and field corrections | S3.16, S3.20, S3.21 | Done |

## Group B: next, needs a design decision first

Buildable with what we have, but each needs a short plan agreed before code.

| Slice | Branch | Scope | Closes | Status |
| --- | --- | --- | --- | --- |
| 16a | `slice/16a-company-enrichment` | `enrich` run: LinkedIn URL and company number from the company website, news checked against the homepage, size (Companies House first), funding and operating geographies, each with a source; discovery queues it | S2.01 (auto fill), S2.02, S2.03, S2.06 (part) | Done |
| 16b | `slice/16b-company-website-reading` | Read the company's own site: a fixed list of pages (about, company, contact, careers, press, news, legal) whose text goes to fact extraction, feeding LinkedIn, company number and legal name; the own-site Tavily search only for sites that give little text. Names of people at the company may be collected (client approved), never logged | S2.02, S2.03, S2.06 (part) | Done |
| 16 | `slice/16-scheduled-discovery` | Cron queues discovery from `search_frequency`; new companies land as `new` for approval, with `approved_by` set on approval; per-project refresh cycle | S1.11, S2.11, S3.13 | Done |
| 17 | `slice/17-vacancy-score-dimensions` | Relevance score split into sector, location, seniority, commercial relevance and agency-demand likelihood, each with a reason; own-role auto-match deferred until there is a live assignment list | S3.17 | Done |
| 18a | `slice/18a-targeting-filters` | City/region, remote/hybrid, revenue, ownership, growth and competitor filters, role title exclusions | S1.02, S1.03, S1.07, S1.09 | Done |
| 18b | `slice/18b-targeting-templates` | Saved targeting templates: save from a project, start a new project from one | S1.20 | Done |

## Internal tooling

Not in the original requirements; helps run and debug the system.

| Slice | Branch | Scope | Closes | Status |
| --- | --- | --- | --- | --- |
| 21 | `slice/21-activity-page` | Activity page: worker heartbeat, org-wide queue, recent failures, next due times; the worker runs schedule checks and the page can run one now. Chosen over Celery and Redis, which would duplicate run state outside Postgres and fight the async handlers | | Done |
| 22 | `slice/22-schedules` | Org default schedule an admin edits; per-project frequency and run time; refresh every 4 or 12 hours; time-of-day slots in UK time | S1.11 | Done |
| 23 | `slice/23-schedules-switch-cancel` | `SCHEDULES_ENABLED` switch so dev and debugging never queue scheduled runs (badge, banner and "Paused" in the UI); cancel a queued run, or all queued runs as an admin | | Done |
| 24 | `slice/24-company-refresh` | Per-company refresh override (e.g. a priority account every 2 hours); a project refresh skips companies checked since their own slot | | Done |

## Group C: later, wait for real target data

Large, and risks the 90% live-accuracy target. Start only when real target lists show the need.

| Slice | Branch | Scope | Closes | Status |
| --- | --- | --- | --- | --- |
| 19 | `slice/19-search-role-discovery` | Find roles via search as `possibly_live` or `unverified`, never `verified_live`; dedupe against ATS roles with `duplicate_of`; agency advert flag | S3.05, S3.12, S3.15, S3.18 | Done |
| 20 | `slice/20-news-signals` | News, funding and expansion announcements as company evidence and hiring signals | S2.06, S3.06, S3.09 | Done |
| 20b | `slice/20b-project-signals` | Project "Signals" tab: recent signals across its companies, newest first, flagging companies with no live roles (pre-vacancy BD intelligence) | S3.06 (BD view) | Done |

## Follow-ups from the 8 Nov 2026 live ATS test

A live test of 30 UK companies against the public ATS APIs found three gaps that `fix/ats-board-accuracy` left out of scope. Each needs a short plan first.

| Item | Finding |
| --- | --- |
| Discovery fills `careers_url` | `fix/careers-url`: discovery saves the careers page the homepage links, and refresh looks one up for any company without one. Done |
| Workable source | In the `fix/careers-url` live check both companies tried (Yapily, Plum) post roles on Workable. Done in slice 25b |
| Teamtailor source | 9 Nov 2026: Sokin (`careers.sokin.com`) runs on Teamtailor with 58 live roles; refresh found none. Its listing page has no JSON-LD, but `<careers host>/jobs.rss` lists every role with title, link, guid, posted date, remote status, locations and department, and each job page has a `JobPosting`. Done in slice 25a |
| Refresh scoring budget | `REFRESH_MAX_LLM_CALLS` (20) left 102 of 402 candidate roles unscored on a project's first refresh. `fix/refresh-scoring-budget`: cap 100, four calls at once, and titles naming a target role skip the seniority rule. Done |
| Vacancy visibility | `fix/vacancy-visibility`: the Vacancies tab says how many roles it hides below the threshold or has yet to score, the company page shows each role's project score, and roles ruled out on their first pass are stored at 0 instead of skipped. Done |
| Discovery rounds | A run stopped on `DISCOVERY_MAX_ROUNDS` (3) with 11 of 25 companies after 9 of 40 LLM calls |

## Follow-ups from the 26e live checks (22 Nov 2026)

| Item | Finding |
| --- | --- |
| Criteria strictness | `fix/discovery-criteria-strictness`: the plan wrote a growth rule from the description ("growing fast") in 3 of 6 compiles and narrowed the HQ rule to London in 2 of 3 fintech compiles. Now rules come only from listed fields, locations are alternatives, and `other` rules with no growth, competitor or keyword field are dropped; 6 of 6 compiles give HQ (UK), sector, size and funding only. Live run on the fintech test project (count 10): 3 found of 230 analysed (before: 1 of 196), $0.20 reported; Curve (acquired) and iplicit (PE backed) saved with `funding_stage_conflict` flags, one already in the project. Done |
| Fintech yield | `fix/discovery-yield-check` (22 Nov 2026), count 10 each, criteria clean in all runs. Fintech with `EXA_FUNDING_RECENT_YEARS=5`: 2 found of 210 analysed, Exa `completed` (ran dry), $0.128 reported; Modulr (fit 93) and Volt.io (fit 91) saved with no review flags, so better fits than the 3-year run (Curve and iplicit, both flagged) but no more of them. Healthtech at the default 3 years: 9 found of 136 analysed, $0.545 reported, fits 65 to 98, one flagged. So discovery is not broken; the shortfall is the fintech brief, where about 30 companies are already in the project and excluded and few other UK fintechs pass 100 to 1,000 staff plus Series B to D. Keep the 3-year default. Open: a wider fintech size band is the remaining lever, a change to that project's criteria for its owner to decide; consultants should read Exa's `completed` stop as "the brief is exhausted", not as a fault |
| Previewed plan | `fix/discovery-previewed-plan` (22 Nov 2026): the preview saves its plan in `discovery_previews`; the dialog's "Find companies with these criteria" starts discovery with `{target, preview_id}`, and the run sends Exa that plan while the company criteria are unchanged and the preview is under a day old (else it compiles and records `preview_stale`). Live check on the fintech test project: run b3899355 had `plan_source: preview`, made no plan LLM call, and its `exa_query` and 4 `exa_criteria` matched the preview word for word. Exa found 0 of 245 analysed (the brief is exhausted, as the yield check found) and reported $0.00 plus the $0.01 preview estimate. Old preview rows: each new preview now deletes the project's previews older than 24 hours (`fix/discovery-preview-cleanup`). Done |
| Cost estimate | `fix/exa-cost-breakdown` (22 Nov 2026): across 8 discovery searches Exa charged $0.049 to $0.0705 per company found (we estimate $0.07) and analysed companies were usually free (245 analysed, 0 found: $0.00), except the first fintech run ($0.42 for 1 found of 2,078 analysed), which our $0.0002 per analysed covers. Our estimate was at or above Exa's figure in all 8, so the numbers stay. Finished searches and research runs now keep Exa's split (`cost_agent_compute`, `cost_search`) in `exa_calls.units`. Done; refit once several searches carry the split |

## Group D: blocked

| Item | Blocked on | Coverage |
| --- | --- | --- |
| Slice 12: eval and deploy | Paused; see `PLAN.md` | |
| Permissions beyond owner/collaborator | Decide which roles are needed | S1.13 |
| Crunchbase and funding databases | Licence | S2.07 |
| LinkedIn Jobs | Authorised access | S3.04 |
| Workday and other ATS | Real targets that use them | S3.03 |

## Open questions

- Should 100 companies and daily discovery be fixed, or defaults an org can change?
- Own-role auto-match needs a list of the firm's live assignments to match against.
- What permissions do collaborators need beyond view and edit?
- Funding data beyond Exa needs a licensed provider (Crunchbase or similar).
- Discovery defaults to weekly because each run costs money (about $0.50 to $1 a week per project at 20 companies).
