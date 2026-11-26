# Demo video: run of show

The full Hiring Radar flow, recorded from a laptop on the demo org "Demo Search Partners". Every company, role and person is fictional (`.example` domains). Each slice from 28 on adds one scene here.

## Before recording

- [ ] Reset the demo org (setup step 1) right before the take, so dates read "Due today" and the queues are clean.
- [ ] Clear Mailpit (its "Delete all"), so the inbox shows only this take's emails.
- [ ] API, worker (both with `PEOPLE_FEATURES_ENABLED=true` and `DEMO_LIVE_LLM=true`), frontend on :3001 and Mailpit running; Phoenix too if you will show a trace.
- [ ] Signed in at http://localhost:3001 as the demo user.
- [ ] Browser window at least 1440 pixels wide, zoom 100%, bookmarks bar and other tabs hidden; Mailpit open in a second tab.
- [ ] Do Not Disturb on, so no notifications cross the recording.
- [ ] Record on a weekday: Northwind's follow-up then reads "Due today" (at a weekend it shows overdue since Friday).

## Running time

About 8 minutes for all seven scenes at a calm pace: scene 1 about 75 seconds, 2 about 30, 3 about 45, 4 about 75, 5 about 75, 6 about 75, 7 about 75. The AI steps take 3 to 15 seconds each (drafts are the slowest); the screen shows a working message meanwhile, so talk over it.

For a 2 to 3 minute LinkedIn cut: keep scenes 1, 4, 5, 6 and 7; in scene 5 skip the rejection; in scene 7 skip the class change; say scenes 2 and 3 in one line ("it finds the fictional person in the role and picks the best anonymised candidate") over a few seconds of each card.

## Setup

Run from `backend/` unless noted. This uses its own ports, so a normal `fastapi dev` on :8000 and `pnpm dev` on :3000 can keep running.

1. Reset the demo org:
   `uv run python -m app.features.demo.seed load --org-id <demo org id>`
2. Phoenix (optional, to show traces): `uvx --from arize-phoenix phoenix serve`
   Mailpit, the local inbox every outreach email goes to (install once with `brew install mailpit`):
   `mailpit --listen 127.0.0.1:8025 --smtp 127.0.0.1:1025`, inbox at http://localhost:8025
3. Replay API on :8001:
   `DEMO_MODE=replay DEMO_LIVE_LLM=true PEOPLE_FEATURES_ENABLED=true SCHEDULES_ENABLED=false CORS_ORIGINS='["http://localhost:3001"]' uv run fastapi run app/main.py --port 8001`
4. Replay worker:
   `DEMO_MODE=replay DEMO_LIVE_LLM=true PEOPLE_FEATURES_ENABLED=true SCHEDULES_ENABLED=false uv run python -m app.worker`
5. Frontend on :3001 (from `frontend/`):
   `NEXT_PUBLIC_API_URL=http://localhost:8001 NEXT_PUBLIC_DEV_PASSWORD_LOGIN=true pnpm build && pnpm start -p 3001`
6. Sign in at http://localhost:3001 as the demo user.

`PEOPLE_FEATURES_ENABLED=true` turns on contacts, candidates, outreach and tasks; the worker needs it too, since the candidate, draft and follow-up runs check it. They work only in a demo org, whatever the setting says. `DEMO_LIVE_LLM=true` sends the generative steps (`demo/limits.LIVE_LLM_NODES`) to OpenAI on the fictional data, a fraction of a cent each; ATS feeds, news and refresh scoring still replay, so they look the same on every take. Leave it off to replay recorded answers at no cost.

Afterwards stop the API, worker and :3001, and rebuild the frontend with the default env (`pnpm build`).

## Scenes

### 0. Start from a blank project (slice 27c)

1. **Projects**, **New project**: name it, target 10 companies, description "UK fintech scale-ups likely to hire a CFO or COO", location UK, sectors fintech, payments, lending, sizes 50-500, stages Series A, Series B, Series C. **Create project**.
2. **Runs**, **Preview search**: the criteria the AI wrote, each tagged, and sample companies for the query.
3. **Find 10 companies with these criteria**: the run log shows the search, "Exa found 4 of 10… 9 of 10" and each company as it is found, then the checks, scores and save, in about 20 seconds. A company details run follows by itself.
4. **Companies**: the found companies with fit scores and reasons. A second **Find companies** appends a search that skips what the first found; Thistledown Pay comes back with **Needs review** (Exa contradicts itself on its stage). Harbourline never appears: it is an existing client on the Exclusions page.
5. Set Kestrel Ledger and Copperleaf Credit (found by this run, not seeded) to **Monitoring**, then **Refresh vacancies** and **Check news**: Kestrel's CFO role and its Series B news appear. Pursue the CFO role and carry on with scenes 1 to 7 on it, or on the seeded Brightvault COO.

Talking points: the run is the real discovery code; only Exa, the company sites and the job boards are replayed from fictional data, so it looks the same on every take and costs nothing; every company must pass our own checks, and anything Exa contradicts is flagged for a person to review.

### 1. Pursue a role, and see who owns the hire (slice 28)

1. Open "UK fintech scale-ups: finance and operations leaders", Vacancies tab.
2. On Brightvault's Chief Operating Officer, click **Pursue**. The button becomes "In pipeline".
3. Open the **Pipeline** tab. The seeded opportunities (Northwind Pay CFO, Tallyhawk's Berlin office news) sit beside the new one, which shows "Working out the likely hiring manager…" and then fills in, for example "CEO, High confidence".
4. Open it. Show the reasoning and alternatives, and the timeline: pursued, then the likely hiring manager.
5. Click **Correct**, change the role (for example to "Founder and CEO"), save. The timeline adds the correction with your name, and the project's History tab records it.

Talking point: the hiring manager is a role, never a person; it comes from the company's size, stage and the role, and a consultant can always correct it.

### 2. Find the person who holds the role (slice 29)

1. On the Brightvault opportunity from scene 1, the **Contact** card says "Find the person holding Founder and CEO at Brightvault" (the role you corrected). Click **Find contact**.
2. The fictional CEO appears with a "Fictional contact" badge, title and email. If the alternatives found more people, **Other people found** lets you switch.
3. The timeline adds "Found N people; best match: Chief Executive Officer": it names the role, never the person.

Talking points: contact providers plug in behind one interface (a paid provider would replace the fake one); people features exist only in a demo org; a do-not-contact or restricted company is never looked up; Remove erases the person everywhere.

### 3. Lead with a relevant candidate (slice 30)

1. Open **Candidates** in the header: anonymised, fictional profiles (a career, never a name). Optionally add one to show the form's "no names or contact details" rule.
2. Back on the Brightvault COO opportunity, the **Candidate to lead with** card: click **Pick candidate**. It shows "Matching…", then the chosen profile (for example the COO who launched regulated investing products), a fit score and two or three reasons tied to Brightvault's ISA launch and the CEO as hiring manager.
3. Show **Choose another**: a consultant can always override, and a re-run never replaces their choice.
4. The timeline adds "Lead with: …".

Talking points: rules shortlist the pool first (sector, seniority, title), so the AI only weighs the strongest ten and the cost stays flat; the AI must pick from what it was shown, and its reasons may not contain contact details; the pool exists only in the demo workspace.

### 4. Draft the first email, and check every fact (slice 31)

1. On the Brightvault COO opportunity (hiring manager, contact and candidate from scenes 1 to 3), the **Outreach draft** card: click **Draft email**. It shows "Drafting…" (about 10 to 15 seconds), then the subject and email: it greets Isolde by first name, leads with the candidate, ties them to Brightvault's ISA launch and Manchester growth, and ends with your sign-off. The wording changes on every take; the facts do not.
2. Point at "Every fact checked against what we hold", and open **What it was allowed to use**: the numbered facts the model had to cite.
3. Edit a line to add something we do not hold, for example "after your £45m round", and **Save changes**: the toast says "Draft saved, 1 to check", Submit for approval turns off, and the amber box above the subject flags "Not in what we hold: £45m" (scroll up a little to show it). Take it out and save again: the flag clears.
4. The timeline shows "Email drafted" and "Draft edited".

Talking points: the model may only use numbered facts built from what the system stores, and must say which fact each claim rests on; rules then check every number, amount and stage against those facts and catch contact details, so a consultant sees anything invented before it can be sent. Nothing is sent from here: approval comes next.

### 5. Approve and send, into a local inbox (slice 32)

1. On the Brightvault COO opportunity, the email drafted in scene 4: click **Submit for approval**. Open **Outreach** in the header: it is **Waiting for approval**, submitted by you. Read it. (Northwind Pay's first email is already under **Sent**: it went out a few days ago.)
2. Show a rejection: **Reject** with a reason ("Shorten the second paragraph"). On the opportunity, the email card shows the reason; edit, save and **Submit for approval** again.
3. **Approve and send**. The card says "Sent to Isolde Brannigan, CEO on …"; open the inbox from the toast or the card: the email is there in Mailpit, to a fictional `.example` address, ending with a line on how to opt out.
4. The timeline: submitted, sent back, edited, submitted, approved, email sent, follow-ups scheduled.

Talking points: nothing leaves without approval; the approver is recorded; flagged drafts cannot be submitted; and the sending code itself refuses any mail server other than this machine and any address that is not a fictional `.example` one, so the demo can never email a real person. Every email carries an opt-out line and a List-Unsubscribe header, added by the sending code so no draft can drop them.

### 6. Follow up, and stop when they reply (slice 33)

1. Open **Tasks** in the header: Northwind Pay's **Follow-up 1** is **Due today** (its first email went out three working days ago; recorded at a weekend it shows overdue since Friday); Follow-up 2 is due next week. Brightvault's two follow-ups from scene 5 are there too, not due yet.
2. Open the Northwind opportunity. The **Follow-ups** card lists both. Click **Draft follow-up**: "Drafting…", then a short nudge, "Re: A CFO for Northwind Pay's next stage", with one new point from what we hold (the month-end close, the Amsterdam office) and every fact checked. **Draft follow-up** on Follow-up 2 stays off until it is due (hover shows "Due in … days"), and even then until Follow-up 1 is sent or skipped.
3. **Submit for approval**, then **Approve and send** on the card (or from Outreach, where it shows "Follow-up 1"). In Mailpit, open it and show the headers: `In-Reply-To` points at the first email, so a mail client files it in the same thread (the seeded first email was never in this Mailpit, so the inbox shows the follow-up alone).
4. Leave Follow-up 2 open: the reply arrives in scene 7, and it stops by itself.
5. Optional, a second reason: on the **Exclusions** page add Kind **Company name**, "Brightvault", category **Existing client** (or Kind **Domain**, `brightvault.example`). Within a minute the worker's stop check ends its follow-ups: the **Stopped** tab shows "Stopped: Brightvault is now a client".

Talking points: follow-ups fall on working days and go through the same fact check and approval as the first email; the stop rules live in one place (a reply, an unsubscribe, a do-not-contact or restricted exclusion, the company becoming a client or live assignment, the opportunity or role closing, and at most three emails to a company in 30 days); a reply anywhere at a company stops the others there too; every stopped task says why. For a reply you don't want to paste, **Mark as replied** on the Follow-ups card does the same stop by hand.

### 7. Read the reply, and let it steer the follow-ups (slice 34)

1. On the Northwind opportunity (stage **Contacted**), the **Replies** card: open **Use an example** and pick "Asks for a call" (Tamsin proposes Tuesday morning), then **Add and classify**. It shows "Reading the reply…", then a green **Meeting** chip, high confidence, the reason, "Moved to Meeting · follow-up stopped", and the next step. The stage in the header is now **Meeting**, and Follow-up 2 reads "Stopped: They replied".
2. Click **Add call task** next to the next step: the call is filled in for tomorrow with a note; click **Add**. It appears on the Follow-ups card and on **Tasks**.
3. On the Brightvault opportunity (sent in scene 5, two follow-ups waiting), pick the "Out of office" example and **Add and classify**: a grey **Out of office** chip and "Follow-ups wait until …", the working day after the return date in the message, about a week out. The stage stays **Contacted**, and on the Follow-ups card both follow-ups jump past that date, keeping their gap.
4. Show the one-click correction: change the class to **Interested**: "Moved to Engaged · follow-ups stopped". Change it back to **Out of office**: the follow-ups reopen and wait again, the stage returns to **Contacted**. The timeline records each change with your name.
5. Open the **Pipeline** tab: the stage badges and filter show Northwind in Meeting and Brightvault back in Contacted.

Talking points: there is no inbox connection in the demo, so replies are pasted; the AI reads each one and says how sure it is, and the screen says exactly what it changed; one click corrects it, and a misread auto-reply costs nothing because the follow-ups come back; an out-of-office reply pauses follow-ups instead of ending them; replies are the person's own words, stored only in the demo workspace and never written to logs.
