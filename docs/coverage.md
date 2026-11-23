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
