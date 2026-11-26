# Requirement coverage

Every product requirement, paraphrased, with what is built and which slice closes the gap. Update a row when a slice changes it. IDs are stable: never renumber, only add.

Status: **Done**, **Partial** (works but short of the requirement), **Column only** (schema exists, nothing fills or reads it), **Missing**, **Deferred** (decided not yet, with reason), **Blocked** (needs a product decision, access or a licence).

Source: the stages 1 to 3 requirements, written in our own words. Reviewed against main at `9d56b94`.

Slices 26a to 26f (`exa-design.md`) rebuild discovery, enrichment, signals and search roles on Exa. Rows marked "(Exa rebuild)" keep their status; the slice named there rebuilds them, and its merge updates the notes.

## Stage 1: Project targeting

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S1.01 | Project name | Done | | 02 |
| S1.02 | Geography, city/region | Done | `locations` (country) plus `regions` (cities or regions), read by discovery and scoring | 18a |
| S1.03 | Remote/hybrid preference | Done | `workplace_models`; roles with another known model are filtered out, unknown ones go to the LLM | 18a |
| S1.04 | Sector and sub-sector | Done | Free-text `sectors` | 02 |
| S1.05 | Job families | Done | `target_roles` | 02 |
| S1.06 | Seniority and keywords | Done | | 02 |
| S1.07 | Include/exclude role synonyms | Done | `target_roles` takes synonyms; `exclude_role_keywords` rules titles out by whole word | 18a |
| S1.08 | Company filters: size, stage, funding, named accounts | Done | `company_sizes`, `funding_stages`, `example_companies` | 02 |
| S1.09 | Company filters: revenue, ownership, growth signals, competitors | Done | `revenue_ranges`, `ownership`, `growth_signals`, `competitors` steer discovery queries and fit scoring; weighed only on evidence, no hard filter since we hold no revenue or ownership data | 18a |
| S1.10 | Target volume, configurable, default 100 | Done | Default 100; one run rarely reaches it under the current discovery caps | 13 |
| S1.11 | Search frequency, daily by default | Partial | Org default an admin sets; each project can choose its own frequency and UK run time. Discovery now defaults to weekly (26e), not daily, because each Exa run costs money; daily is still a choice, and refresh stays daily by default (every 4 or 12 hours possible). Client asked whether weekly is acceptable. The worker checks every 5 minutes | 13, 16, 21, 22, 26e (Exa rebuild) |
| S1.12 | Owner and collaborators | Done | | 02 |
| S1.13 | Permissions | Blocked | Only owner/collaborator; decide which roles are needed | |
| S1.14 | Exclusion categories: clients, live assignments, do-not-contact, restricted | Done | `category` on every exclusion, plus `other` for older rows | 13 |
| S1.15 | Editable after launch | Done | | 02 |
| S1.16 | Add companies manually | Done | One at a time | 11b |
| S1.17 | Upload company lists | Done | CSV upload to a project with a chosen status; skipped rows reported with reasons. The upload queues an `enrich` run for the companies it added (26c) | 14, 26c (Exa rebuild) |
| S1.18 | Priority accounts | Done | `priority` status | 06 |
| S1.19 | Clone projects | Done | | 02 |
| S1.20 | Reusable targeting templates | Done | Org-wide templates of project criteria: save from a project, start a new project from one, rename and delete on /templates | 18b |

## Stage 2: Company discovery

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S2.01 | Name, domain, HQ, sector, summary, size, funding | Done | Discovery on Exa (26b) fills HQ, size, funding stage and date and careers from Exa enrichments, each with a source; facts citing only LinkedIn or funding databases are dropped, and a conflict leaves the field blank with a review flag. The `enrich` run (Tavily until 26c) fills LinkedIn, the company number and remaining blanks; Companies House accounts type first for size | 07, 16a, 26b, 26c (Exa rebuild) |
| S2.02 | LinkedIn company URL | Done | From the link on the company's own website (homepage or pages read by 16b); empty when the site has none. LinkedIn is never fetched or searched | 16a, 16b |
| S2.03 | Operating geographies | Done | `operating_geographies` from the company's own pages, then Exa's operating-countries enrichment with its source for companies Exa has not seen (26c) | 16a, 16b, 26c (Exa rebuild) |
| S2.04 | Match reasons with evidence | Done | Rebuilt on Exa (26b): reasons may only link references and evidence held; Exa's own criteria verdicts are shown to the scorer as unverified | 07, 26b (Exa rebuild) |
| S2.05 | Sources: website, web search, Companies House | Done | Exa Websets search the web for discovery (26b), the company's own website is read and must load, and Companies House checks the number it prints | 07, 26b (Exa rebuild) |
| S2.06 | Sources: announcements, publications, TechCrunch, directories | Done | Enrichment reads the company's own press pages; Exa enrichments cite announcements and press (26b, 26c); the weekly `signals` run reads industry news through Exa news search (26d), anchored to the company and quote-checked. Directories and funding databases stay out (S2.07) | 16a, 16b, 20, 26c, 26d (Exa rebuild) |
| S2.07 | Sources: Crunchbase and funding databases | Blocked | Licence | |
| S2.08 | Fit score and statuses | Done | | 06, 07 |
| S2.09 | Dedupe by canonical domain | Done | Rebuilt in 26b: the homepage's final domain after redirects is the company's domain, the one Exa gave becomes a redirect alias, and a same-name company on another domain is flagged as a possible duplicate (fixes the spike's Scarlet x3, Semble x2) | 06, 26b (Exa rebuild) |
| S2.10 | Dedupe by brands and subsidiaries | Done | Consultants add and remove brand and subsidiary domains; discovery, adds and uploads resolve them. Merging two existing companies is not supported | 14 |
| S2.11 | Periodic discovery of new companies, proposed for approval | Done | Scheduled discovery (26e: an appended Exa search of up to 20 per run, within the org's monthly cap) saves finds as `new`; project page links to them; moving to Monitoring or Priority approves (`approved_by`). Finds new companies generally, not specifically newly formed or funded ones (slice 20 adds news signals) | 16, 26e (Exa rebuild) |

## Stage 3: Vacancy monitoring

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S3.01 | Careers page source | Done | JSON-LD JobPosting reader | 10 |
| S3.02 | Greenhouse, Lever, Ashby | Done | Plus board probing | 08, 10 |
| S3.03 | Workday and other ATS | Partial | Teamtailor (Sokin) and Workable (Yapily, Plum) done; others added per ATS when real targets use them | 25a, 25b |
| S3.04 | LinkedIn Jobs | Blocked | Needs authorised access; no scraping | |
| S3.05 | Search engines and job indexes | Done | One Exa search per company per day (26d) finds adverts on job boards and indexes, published in the last 30 days; stored as search roles, never `verified_live`, and `possibly_live` when dated | 19, 26d (Exa rebuild) |
| S3.06 | Funding and press hiring signals | Done | `company_signals` from Exa news (26d): funding, expansion, leadership, acquisition, product, hiring growth and restructuring news, dated and linked, on the company page; the project Signals tab lists them and flags companies with no relevant role open. A funding article newer than the stored round adds a review flag. On demand, "Research this company" adds sourced research notes from one Exa Agent run (26f), never as facts | 20, 20b, 26d (Exa rebuild), 26f |
| S3.07 | Core vacancy fields (title, URL, source, job ID, location, workplace, type, extract, dates) | Done | | 09a |
| S3.08 | Closing date if published | Done | `closes_at` from JSON-LD `validThrough`; Greenhouse, Lever and Ashby publish none | 13 |
| S3.09 | Hiring signals per vacancy | Done | Each role shows its company's signals from the last 90 days, and scoring weighs them in agency demand | 20 |
| S3.10 | Matching projects | Done | `project_vacancies` | 09b |
| S3.11 | Statuses: verified live and closed | Done | | 09a |
| S3.12 | Statuses: possibly live and unverified | Done | `possibly_live` for manual roles and dated search results; `unverified` for undated search results; both badged and filterable | 13, 19 |
| S3.13 | Configurable refresh cycle | Done | `refresh_frequency` per project: daily, weekly or manual | 16 |
| S3.14 | Close roles when links disappear | Done | | 09a |
| S3.15 | Dedupe repostings and cross-postings | Done | Search roles matching a live ATS or careers-page role (title, typos, location), or an earlier search copy, get `duplicate_of` and are hidden | 19 |
| S3.16 | Preserve job history | Done | Timeline from `vacancy_events` in the expanded vacancy row | 15 |
| S3.17 | Score by sector, location, seniority, commercial relevance, agency demand | Done | Five scored parts with a reason each beside the overall score; shown as a score breakdown in vacancy details | 17 |
| S3.18 | Flag staffing-agency adverts | Done | Recruiter domains and "our client" wording first, the LLM's reading otherwise; badged and scored 0 | 19 |
| S3.19 | Flag the firm's own roles | Partial | Manual "Our role" toggle; auto-match deferred in slice 17 until there is a live assignment list to match against | |
| S3.20 | Manual vacancy additions and corrections | Done | Manual roles (`possibly_live`) and field corrections that survive refresh | 15 |
| S3.21 | Capture who changed what | Done | History tab on the project, History card on the company page | 15 |

## Stages 4 to 11

Source: the later stages of the product plan, written in our own words on 23 Nov 2026 for the portfolio build. Free or local substitutes replace the paid tools the original plan named (Lusha, Outlook, Teams, e-signature). People are fictional, and person-level features stay off by default. Slices are in `roadmap.md`.

### Stage 4: Hiring manager

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S4.01 | Pursue a vacancy, or a signal with no vacancy yet, as an opportunity in the project's pipeline | Done | "Pursue" on vacancy rows and Signals rows; the project's Pipeline tab lists them; pursuing again returns the same one | 28 |
| S4.02 | Likely hiring manager named as a role (for example "CEO" for a first CFO), with reasoning and confidence; never a person | Done | `hiring_manager` run, one fast LLM call each; replies with an email, link or over-long role are dropped; up to two alternative roles | 28 |
| S4.03 | Consultant corrects the hiring-manager role; audited | Done | Correct dialog takes a job title only; the run never overwrites it; timeline and project History record it | 28 |
| S4.04 | Opportunity page with a timeline of everything that happened on it | Done | `/opportunities/[id]`: stage, source, hiring manager, company facts, timeline from `opportunity_events` | 28 |
| S4.05 | Person-level search for the hiring manager, behind a switch that is off by default, on fictional fixtures only | Done | Find contact on the opportunity page, behind `PEOPLE_FEATURES_ENABLED` plus a demo org; fictional people only | 29 |

### Stage 5: Contact enrichment

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S5.01 | Contact provider interface, so a provider can be swapped without touching callers | Done | Replaces Lusha. `integrations/contacts/` `PROVIDERS`; a provider is one `find_people(domain, roles)` function; the registry validates what it returns | 29 |
| S5.02 | Fake provider that returns fictional contacts only and refuses any domain not on `.example` | Done | `fake.py` reads fictional people from the demo dataset and raises for any non-`.example` domain | 29 |
| S5.03 | Contacts stored with their source, never logged, hidden in traces | Done | `contacts` table with source; names and emails never in logs, traces, audit rows or timeline events; Remove erases the person | 29 |
| S5.04 | Do-not-contact and restricted exclusions block contact lookup and outreach | Done | Lookups refused and the card warns at do-not-contact and restricted companies; submitting and approving an email are refused there too (slice 32) | 29, 32 |

### Stage 6: Outreach drafts

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S6.01 | Candidate pool of anonymised fictional profiles (no names): headline, sector, achievements | Done | `/candidates` page and routes, behind the people switch; anonymised (no name, contact or employer fields, contact details refused); nine fictional demo profiles | 30 |
| S6.02 | Best candidate profile for an opportunity, with reasons | Done | `candidate_match` run: rules shortlist of 10, smart-model pick with score and reasons, consultant override that a re-run never replaces | 30 |
| S6.03 | Outreach email to the hiring manager, led by that candidate profile and citing the role and signals; editable | Done | `outreach_draft` run writes the first email from numbered facts, led by the picked candidate and the role or news; editable on the opportunity page | 31 |
| S6.04 | Drafts state only facts we hold (role, signal, candidate); anything else is flagged | Done | The model cites a fact for every claim; rules flag uncited claims, numbers and stages not in the facts, and contact details, on the reply and every edit. Numbers written as words are not checked | 31 |

### Stage 7: Approval and sending

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S7.01 | Approval queue: submit, edit, approve, or reject with a comment; who approved is recorded | Done | Submit, approve, or reject with a comment; edit a rejected email and resubmit; flagged drafts cannot be submitted; submitter and approver recorded; self-approval allowed | 32 |
| S7.02 | Approved emails go only to a local SMTP sandbox (Mailpit); other hosts and non-`.example` recipients are refused | Done | Approve sends at once through `integrations/mail.py`, which refuses any SMTP host but this machine and any address not on `.example`, in code; Mailpit is the local inbox | 32 |
| S7.03 | Sent emails appear on the opportunity timeline | Done | `email_sent` (or `send_failed`) on the opportunity timeline; the card shows who it went to and when; Outreach page Sent tab | 32 |

### Stage 8: Follow-ups

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S8.01 | Follow-up tasks (email or call) with due dates after a send, on a task list | Done | Two email follow-ups at 3 and 7 working days after a first email is sent; call tasks added by hand; Tasks page and a Follow-ups card | 33 |
| S8.02 | Follow-up emails are drafted and go through the approval queue | Done | `follow_up_draft` run from the first email's facts plus the earlier emails, same fact check, same approval and Mailpit path, threaded with `In-Reply-To` | 33 |
| S8.03 | Stop rules: a reply, an unsubscribe or do-not-contact, the role closing, the company becoming a client or live assignment, a touch limit; each stopped task says why | Done | One pure rule plus the checks that call it (marks, follow-up actions, a worker sweep every minute); also a reply elsewhere at the company; touch limit 3 emails per company in 30 days; replies marked by hand until slice 34; opt-out line and List-Unsubscribe on every email | 33 |

### Stage 9: Replies

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S9.01 | Paste a reply onto an opportunity | Done | No inbox connection: a Replies card with a paste box, received date and, in the demo, fictional examples; Delete reply erases the text | 34 |
| S9.02 | Classify it (interested, meeting, not now, not interested, referral, out of office, unsubscribe) with a reason and a suggested next step | Done | `reply_classify` run (fast model) with confidence, reason and next step, a return date for out of office and a referral role; rules reject contact details and names | 34 |
| S9.03 | The class moves the opportunity stage and applies stop rules; the consultant can override | Done | Stages widened (contacted, engaged, meeting, nurture); every real reply runs the slice 33 stop rules, out of office pauses follow-ups instead; one-click class change re-applies, and a change to out of office reopens what it stopped | 34 |

### Stage 10: Call notes

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S10.01 | Upload (text, markdown, VTT) or paste a call transcript or notes | Paused | Replaces Teams notes | 35 |
| S10.02 | Summary: the brief, timing, objections, fee signals, next steps; roles only | Paused | | 35 |

### Stage 11: Proposal and terms

| ID | Requirement | Status | Notes | Slice |
| --- | --- | --- | --- | --- |
| S11.01 | Proposal drafted from the opportunity, call summary, candidate profile and the firm's standard terms (fee, guarantee) set in Settings; editable | Paused | | 36 |
| S11.02 | Export the proposal as PDF | Paused | | 36 |
| S11.03 | Upload signed terms manually; the opportunity becomes won; the file can be downloaded | Paused | | 37 |
| S11.04 | E-signature integration | Deferred | Needs a paid account; manual upload instead (S11.03) | |
