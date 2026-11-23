# Spike: Exa Websets and Agent API vs current discovery

Run on 20 Nov 2026 on branch `spike/exa-websets` (code in `backend/spikes/exa/`,
never merged). Question: is Exa good enough to rebuild discovery and enrichment
around it?

> **Correction (21 Nov 2026, while planning the rebuild):** the Websets API
> does report cost. Each finished search carries `costDollars` (`total`,
> `agentCompute`, `search`), and the saved responses show v1 $0.259, v2
> $0.238 and healthtech $1.126 (the last matches the $1.12 balance drop). The
> spec says the figure is final once the webset is `idle`, is only returned
> to pay-as-you-go teams, and "is not an invoice record". v1 and v2 together
> reported $0.50 against a $0.24 balance change, so reported costs still
> need reconciling with the dashboard. Statements below that Websets return
> no cost are wrong on this point.

## Setup
- Baseline project: "Slice 07 test: UK fintech scale-ups" (25 companies found
  and enriched by the current Tavily + OpenAI pipeline over 4 discovery and 8
  enrich runs).
- Same brief to Exa twice, 10 companies each:
  - **Webset**: entity `company`, 5 criteria (UK HQ; fintech, payments or
    lending; latest round Series B to D; about 100 to 1000 staff; not crypto),
    6 enrichments (funding stage, funding date, headcount, HQ city, careers
    URL, operating countries).
  - **Agent API**: effort `medium`, an `outputSchema` with the same fields.

## Results

| Source | Companies | Also in baseline | HQ | Stage | Round date | Size | Careers URL | Geographies | Sources per company | Cost | Time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline (Tavily + OpenAI) | 25 | n/a | 96% | 36% | 16% | 76% | 60% | 96% | 7.5 | 182 searches, ~250k tokens | 558 s over 12 runs |
| Exa Webset | 10 | 4 | 100% | 100% | 100% | 100% | 100% | 90% | 4.3 | About $0.24 for v1 and v2 together (balance change) | 60 s |
| Exa Agent (medium) | 10 | 7 | 100% | 100% | 100% | 100% | 0% | 0% | 1.8 | $0.36 on the dashboard ($0.10 reported by the API) | 104 s |

Cost notes: the Websets API returns no cost, and the dashboard usage page
does not break Websets out, so Webset costs come from balance changes (see
"Exa costs" below). The dashboard showed $0.36 for the Agent run, although the
run's own `costDollars.total` said $0.10 (12 searches, 0.4 ACU). Use the
dashboard figure until the gap is explained.

- Our exclusion list and the `crypto` keyword blocked none of the Exa companies.
- The Webset reviewed 402 candidates to accept 10. All 50 criteria checks came
  back `yes`, each with reasoning and a source snippet. Every enrichment also
  carries its source.
- New companies the baseline never found. Webset: Vitesse, Griffin, Bumper,
  Stream, Leanpay, Fintech Farm. Agent: Vitesse, Modulr, Griffin.

## Accuracy spot checks
- **Curve**: Lloyds Banking Group bought it (announced Nov 2025, reported
  complete May 2026). The Webset called it "Public" but still passed the Series
  B to D criterion; the Agent called it Series D. Both missed the acquisition.
  The baseline has the same blind spot.
- **Leanpay**: most sources put its HQ in Ljubljana, Slovenia, with London only
  on some profiles. The Webset's UK HQ "yes" is doubtful.
- **Funding dates** for some companies are old (Soldo 2021, Paddle 2022).
  They pass "latest round is Series B to D" but are not "growing fast now".

## Findings
1. **Websets is the strongest fit.** 9x faster than the baseline's total run
   time for this volume, near-complete enrichment (funding fields jump from
   16 to 36% to 100%), and per-criterion reasoning with sources that maps
   directly onto our `fit_reasons` and `field_sources`. It also found more new
   companies than the Agent.
2. **The Agent API is cheap but shallow at `medium`.** It returned well-known
   names (7 of 10 already in the baseline), left optional fields empty
   (careers URL, geographies) and cited fewer sources. Better suited to
   enriching one company deeply than to building lists.
3. **Exa's `yes` is not the final word.** About 2 of 10 Webset companies would
   fail a careful consultant check. We still need our own gates: Companies
   House for UK registration (would catch Leanpay), and a recency criterion or
   signal check for ownership changes (would catch Curve).
4. **Cost visibility is a gap.** The Websets API returns no per-run cost, and
   the Agent API's reported cost was lower than the dashboard's ($0.10 vs
   $0.36). The real integration needs a budget guard and should reconcile
   against the dashboard or team usage, not trust per-call figures alone.

## Rerun (v2): recency and independence criteria
Websets allows 5 criteria, so the two new rules were merged into the existing
ones: UK headquarters "and main base, not just a UK office"; fintech and not
crypto as one rule; latest round Series B to D "announced in the last 3
years"; 100 to 1000 staff; "independent: not acquired by and not a subsidiary
of another company".

| Source | Companies | Also in baseline | HQ | Stage | Round date | Size | Careers URL | Geographies | Sources per company | Cost | Time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Exa Webset v2 | 10 | 3 | 100% | 100% | 100% | 100% | 90% | 100% | 5.0 | See v1 | 45 s |

Companies: Abound, Bumper, iwoca, Leanpay, Vitesse, Fnality, Griffin, BKN301,
9fin, OneDome. New vs v1: iwoca, Fnality, BKN301, 9fin, OneDome.

- **Fixed:** Curve dropped out, and so did the old rounds (Paddle 2022, Soldo
  2021).
- **Not fixed:** Leanpay passed again. Exa's profile for it says London, and
  the check has nothing else to go on.
- **New borderline:** Fnality has 85 staff (below 100, accepted as "roughly")
  and builds DLT-based settlement for banks, which passed the "not crypto,
  blockchain or digital-asset" rule. BKN301 checked out (London HQ, Series B
  2025).
- **Exa contradicted itself on iwoca:** the criteria check says Series D on
  2025-08-01, the funding-date enrichment on the same item says 2019-02-18.

### Why the criteria checks miss things
All 100 criteria checks across both runs cite only the company's own site
(with Exa's firmographic profile attached: headcount band, HQ, funding
history). Enrichments are better: 31 to 36 of 59 per run cite only the
company's site; the rest cite outside sources. So a Webset `yes` means "Exa's
company profile agrees", not "independent sources agree". Wrong profile data
(Leanpay's HQ) passes every time, and wording in a criterion cannot fix it.

What this means for the design:
- Treat Webset criteria as a fast first filter, not verification.
- Put the facts we care about (HQ, latest round and date, ownership) in
  enrichments, which do reach outside sources, and check them with our own
  gates: Companies House for UK registration (would catch a non-UK HQ), and a
  recency or ownership check on news signals.
- Flag items where a criteria check and an enrichment disagree (as with
  iwoca) for review instead of saving them as fact.

## Test 2: 30 companies, head to head (21 Nov 2026)
New project "Spike 2: UK healthtech scale-ups" (UK HQ, healthtech or digital
health, Series A to C, 50 to 500 staff, excludes pharma, biotech and drug
discovery), target 30. Tavily side: the real app, discovery runs repeated
until 30 or 4 runs, plus the enrich runs they queue. Exa side: one Webset for
30 with v2-style criteria and the same 6 enrichments.

| | Tavily + OpenAI (current app) | Exa Webset |
| --- | --- | --- |
| Companies | 22 rows, 19 distinct (Semble saved twice, Scarlet three times under different domains) | 27 distinct (asked for 30) |
| Runs / calls | 4 discovery + 4 enrich runs (9, 6, 2, 5 saved) | 1 Webset |
| Time | 359 s of run time | 215 s |
| Found by both | 8 | 8 |
| HQ / stage / round date / size filled | 68% / 23% / 23% / 27% | 100% / 100% / 96% / 100% |
| Careers URL / geographies filled | 68% / 64% | 100% / 93% |
| Sources per company | 3.2 | 4.1 |
| Companies House match (same check both sides) | 6 of 22 | 6 of 27 |
| Usage | 86 Tavily credits (421 to 507 on the dashboard), about 179k OpenAI tokens | $1.12 (balance $19.40 to $18.28 once billed), about $0.04 per company |

The Companies House match is low on both sides because most sites do not
print their company number (13 of 22 and 17 of 27), so it is a weak signal
as currently built.

### Blind spot check (8 random distinct companies per side)
Checked by hand against public sources for UK HQ, healthtech (not pharma),
Series A to C in the last 3 years, 50 to 500 staff, independent.

| Result | Tavily + OpenAI | Exa Webset |
| --- | --- | --- |
| Pass | 3: Ultromics, TidalSense, Qureight | 5: Cyted Health, Brainomix, Evaro, Anima, Lilli |
| Borderline | 2: Patchwork Health (last named round 2022), Flo Health (about 500 to 700 staff) | 1: TympaHealth (Series A April 2023, just outside 3 years) |
| Fail | 3: Numan (last equity 2021), bookable.health (seed only), MYNDUP (Series A 2022) | 2: Suvera (seed 2022; Exa claimed a 2026 Series A), Hexarad (growth equity, not Series A to C) |

Field errors seen on the Exa side: Lilli's stage given as "Public" (it is
private, Series A 2024), and Suvera's round invented. Hexarad's own
enrichment said "Private equity backed" yet it passed the Series A to C
criterion, the same check/enrichment disagreement seen with iwoca.

Other findings:
- Current app bug: discovery saves the same company under several domains
  (Scarlet x3, Semble x2). Worth fixing whatever we decide.
- Keyword exclusion is a plain substring match, so "pharma" flags Evaro (an
  online pharmacy platform). The app's own keyword check works the same way.
- Tavily needed 4 runs and still stopped at 19 distinct companies; later runs
  found fewer new ones (9, 6, 2, 5).

### Verdict
Exa wins this test: more distinct companies (27 vs 19), a better spot-check
pass rate (5 of 8 vs 3 of 8), near-complete data against a quarter filled,
and one call instead of eight runs. Neither side is clean: about a third of
each sample fails a careful check, so our own gates still matter. With 8
companies per side, the accuracy gap is a direction, not a precise
measurement. The Websets cost is still the open question.

## Exa costs (from the dashboard balance)
The Websets API returns no per-run cost and the usage page lists only the
Agent run, so these come from the balance, read after billing caught up.

| Step | Balance | Spend |
| --- | --- | --- |
| Agent run (medium, 10 companies) | $20.00 to $19.64 | $0.36 |
| Webset v1 and v2 (10 companies each) | $19.64 to $19.40 | $0.24 |
| Webset healthtech (27 companies, 6 enrichments) | $19.40 to $18.28 | $1.12 |

- About $0.04 per company with 6 enrichments on the largest run (the smaller
  runs came out near $0.01, so billing for them may have been split across
  readings). Across all three Websets: $1.36 for 47 companies, about $0.03.
- Rough scale: a 100-company project costs about $3 to $4 to discover and
  enrich on Exa. The same 30-company test used 86 Tavily credits plus about
  179k OpenAI tokens on the current app.
- Billing lags by hours, so the real integration needs its own spend
  tracking (counts of searches, items and enrichments) rather than relying on
  the dashboard.

## Recommendation
Go ahead with an Exa-based design: Websets for discovery and enrichment, our
own verification gates kept (exclusions, Companies House, a recency check), and
the Agent API only for deep research on a single company. The v2 rerun
confirms this. Recency and independence criteria remove stale and acquired
companies, but Webset criteria only check Exa's own company profile, so our
gates stay the source of truth. At about $0.03 to $0.04 per enriched
company, cost does not block the move.
