# CRM rewrite — release notes and deploy plan (2026-10)

Branch `claude/rewrite-impl`, built on `claude/crm-fixes` at c044107. Production runs that branch's 0987804 build (`crmfixes2`, Helm revision 256). The rewrite is 613386b..HEAD; the plan it follows is [rewrite/PLAN.md](rewrite/PLAN.md). For the team's view of what changed, see [rewrite/WHATS_NEW.md](rewrite/WHATS_NEW.md).

## Status

- **On staging since 2026-10-28.** Not pushed, not on production. Each deploy needs the owner's explicit go-ahead (CLAUDE.md, Production safety).
- **Merge order:** `claude/prod-capture-2026-10-26` and `claude/crm-fixes` reach `main` first; another session owns both. This branch goes on top of them.

Verification on 2026-10-28, local Docker stack, after main was merged in:
- **Backend:** 1,850 tests pass, 3 skipped: the classic suite (1,527) plus `tests/gtm` (323) on a real Postgres migrated through the whole chain. `ruff check` is clean.
- **Frontend:** `tsc` is clean, 289 vitest tests pass, and the build is OK. ESLint has 0 errors and 1 warning.
- **Migrations:** rehearsed up and back down on a copy of staging's database (see Migrations).
- **Review:** two independent reviews of the merge, the migrations and main's ported rules; every finding that changes behaviour is fixed, and the rest are listed under Not in this branch.
- **Browser:** each module was checked against local data at desktop and 375 px.
- **Zippy:** tested live on Haiku 5.5; the whole test spent about $0.17 of Claude.

Engagement, research and prep, later on 2026-10-28: `tests/gtm` 383 pass and vitest 335 pass. An independent review of the engagement rules found that Instantly, Aircall and tl;dv rows were misread; it's fixed, with tests built from rows shaped like theirs. Research, call prep and meeting prep were run live against Claude on an Appian test account (about $2.08 in all) and checked in the browser.

Research on Haiku 5.5 with search through treg, later on 2026-10-28: `tests/gtm` 387 pass. Account research, call prep and meeting prep ran live through treg on the same Appian account (about $0.07 of Claude and $0.024 of treg credit) and were compared claim by claim with Haiku on Anthropic's search.

## What changes

- **A second backend package, `gtm`, served at `/api/v2`.** It runs in the same app, image and worker as the classic code and reads the same tables.
  - Writes with side effects still go through the classic `/api/v1` endpoints. That covers stage history, alerts, sequences, Instantly, owners and notifications, so all of it behaves as before.
  - New writes live in `gtm`: preferences, picklists, pipeline settings, Zippy, the Data room's new fields, and the lead inbox.
- **Every page is rebuilt on one design system:** My day, Tasks, Prospects, Calls, Sequences, Accounts, Pipeline and deals, Meetings, Marketing inbound, the new Lead inbox, Sales Analytics, Data room, Zippy, Settings and Team, Login and /dial. Old URLs redirect to the new pages.
- **Classic frontend: deleted.** Everyone gets the one rebuilt shell. The rebuilt screens reach the classic API only through `src/shared/api/legacy*.ts`.
- **Classic backend.** All 390 routes are still mounted. These classic behaviours changed:
  - A no-show or reschedule no longer counts as a meeting held.
  - Calendar sync keeps a rep's meeting type unless the invite title changes.
  - CHRO, CCO, CSO and CAO count as C-level for call levels.
  - Red alerts and deal-size checks count live deals only.
  - Spilled pipeline leaves out deals created straight into an exit stage.
  - Milestone rows carry deal ids.
  - New `POST /api/v1/intelligence/{id}/brief` (the sales brief).
  - The Zippy document endpoint fills the proposal, ROI and PoC templates.
  - Every Claude call, classic ones included, is logged in `ai_calls`.
  - **Zippy CC is retired (owner decision, 2026-10-27).** Email now reaches the CRM only from each person's connected Gmail. The shared-inbox job (`sync-gmail-inbox`, `app/tasks/email_sync.py`), its trigger and its settings endpoints are gone, and so is the "Track only CC'd email" switch: mailbox sync can no longer be paused. Nothing logged before changes, and the old aliases stay in the database. Google's account chooser now shows on every connect, so a rep can add a second mailbox (beaconli.com).
  - **Mailbox capture rules:**
    - drafts and chats are never logged; from outside the team, neither are Promotions, Social, Forums, mailing lists, bulk sends or auto-replies;
    - a never-log list of addresses and domains (everyone's, kept by admins and the sales head, plus each person's own) is honoured;
    - a reply goes to the deal its thread is filed on, and a prospect on several deals gets the email on the one still open;
    - a prospect answering an email we sent counts as a reply (`event_type: reply_received`, `reply_via: mailbox`) and ends their sequence;
    - email sent from the CRM is stored under its real Message-ID, and the sync adopts older rows, so it is no longer logged twice.

- **Engagement: one model on every screen.** The board's cards, filters and summary, the deal, account and prospect pages, My day and Deals at risk read the same engagement model:
  - **Two sides.** Every email, call, message and meeting is our touch, theirs, or nothing.
    - Outreach domains (`beaconli.*`) count as ours.
    - Never the client: email between teammates, bulk mail, notes, calls nobody picked up, and opens, clicks and bounces.
    - Count once: Aircall transcripts, tl;dv copies and booking notices.
  - **States.** Waiting on us, Engaged, Cooling, Chasing, Gone quiet or Not started, each with its reason ("They reached out 2 days ago; nobody on our side has since"). The numbers behind them are set in Settings → Pipeline → Engagement.
  - **Record pages.** A panel shows both sides' latest touch, 12 weeks of touches on each side, the response rate, channels, the people engaging and the latest touches. The account's buying committee counts both sides per person.
  - **The board.** Cards show one engagement chip, with a "Waiting on us" count and an Engagement filter.
- **Research with sources.** Account research is rebuilt in `gtm`. Claude Haiku 5.5 searches and reads the web and works from our CRM history and Beacon's knowledge library. With `TREG_TOKEN` set, the searches and page reads go through treg.to (Google's results via Serper, pages via TinyFish), and Claude reads trimmed results; without it, Anthropic's web search and fetch tools. `RESEARCH_MODEL`, `CALL_PREP_MODEL` and `MEETING_PREP_MODEL` change the model.
  - Every point cites its sources: web pages by link, CRM emails, calls and meetings by record. A source the run never saw is dropped.
  - It writes an account's thesis, why now, Beacon angle, about, outbound summary and rep feedback only while they're empty or were last written by research; what a person typed is kept.
  - Earlier research shows, without sources, until an account is researched again.
  - Bulk research is capped at 25 accounts at a time.
- **Call prep, replacing the fixed talking points and objection handles** in the call panel.
  - **A first call** gets a glance line (name, role, one dated trigger), an opener, the problem, two questions, the three likeliest objections and the ask. Battle cards, talking points and a voicemail sit behind "more".
  - **A follow-up** starts from where the last conversation left off: their words, each side's promises marked done or overdue, what's still open and what's changed.
  - It builds on the account's research and every earlier call (with Aircall and tl;dv transcripts), email and meeting. A prep stays current until they do something new.
- **Meeting prep** on the meeting page. It opens with why they took the meeting, the goal, the one thing to learn and the biggest risk, then covers:
  - who's in the room, each attendee researched, and who's missing;
  - their dated situation, and the pains to test as hypotheses;
  - an agenda, with a version to send them;
  - discovery mapped to MEDDPICC gaps;
  - the talk track and demo, objections and battle cards;
  - proof, taken only from Beacon's knowledge library;
  - what success looks like.

  It replaces the classic brief and demo story on the page once it exists.
- **Prep notes of their own.** Beside call prep and meeting prep, a rep can paste notes they gathered elsewhere instead. "Copy context" copies what we know (their record, the account's research, every earlier touch, Beacon's knowledge) as a prompt for their own AI. Pasted notes show with who added them and "not checked"; nothing here costs AI, and they're not in the AI usage audit.
- **Meetings on every record.** Accounts, deals and prospects get a Meetings tab: what's coming up (with prep status), then each past call with its result, who was there, who spoke and for how long (from the transcript's timings), the summary, next steps, tl;dv's notes, and the transcript and recording. A call tl;dv recorded shows once, as its calendar meeting: the meeting page puts the prep and the recording together, and timelines drop tl;dv's duplicate activities. Board meetings and events (three or more outside companies) stay off records. The tl;dv sync reads tl;dv's notes endpoint (the highlights one is deprecated), and calls synced before fetch their notes once. The meeting page now shows real recordings' transcripts and highlights (it read them in the wrong shape).
- **Meetings marked held on their own.** An hourly job marks a meeting that ended with nothing logged as held when tl;dv recorded it with a transcript, its deal moved on to a later stage within three days, or someone on our side emailed one of their attendees within a day with a subject that reads like a follow-up (never an invite, a decline or "sorry we missed you"). It only looks back two weeks, leaves internal meetings alone, and never overrides a rep: any outcome a rep sets, even clearing one, is theirs from then on. The meeting page says "Marked held: tl;dv recorded it" (or the stage move, or the email). In the last 30 days in production, 123 meetings ended with nothing logged; about 9 had a recording, 13 a stage move and 36 a follow-up email.
- **Close dates and values.** Moving a deal into Qualified Lead, the POC stages, Commercial Negotiation or Workshop/MSA asks for a value when it has none (a stage rule, "A value is required", changeable in Settings → Fields → Stage rules); the board's bulk move and Zippy are held to it too. My day asks each AE once a week about their deals the forecast can't place: a real close date that has passed, or none in a stage that shows one. Set a new date or clear it right there; "Not this week" hides the card until Monday. (The "date of meeting" field isn't touched.)
- **Follow-ups clear on any touch.** An email from our side, a LinkedIn or WhatsApp message, or a meeting held with them since the follow-up was set now clears it from My day, the prospect list and the prospect page, like a call always did. Campaign and sequence sends don't count.
- **My day takes in the Inbox's to-dos, and they expire.** My day lists the Inbox's Needs action (apart from follow-ups, next steps and suggested deals, which it already shows from the records). A Needs action item nobody acted on in two weeks expires: it leaves the list and the bell's count, and the Inbox says how many have.
- **Account research and the prospect page.** The account page's two AI briefs are one: the research's thesis, then why now, the opening line, who to reach first and what to watch out for, with the full research a click away. The classic sales brief and its endpoint are gone. Research lists each call once (it listed the call and its recording separately), and meeting prep no longer lists tl;dv's copy of a call beside the calendar one. The prospect page shows whether their email is verified instead of email opens (mail apps and link scanners open everything).
- **A team trend alert.** "The team's activity is falling" (Settings → Alerts, off until switched on, to the people named) compares the team's client meetings, calls and connected calls over the last four weeks with the four before, once a week, and says which fell by more than the set share (25% unless changed).
- **Feature use.** Settings → Feature use shows which pages each role opened in the last 7 days, 4 weeks or 90 days, and who ran research and preps, pasted prep notes or asked Zippy (counted from their own records). Each person counts once a day per page; nothing records what they did there, and "view as" is never counted.
- **Who's in the CRM (Settings › Team).** Admins and people who manage the team see each member as Active now (using it), Idle (the app is open, nothing done for 5 minutes) or Not in the app with when they were last in, plus a "Right now" count and a Presence filter. The open app sends a heartbeat once a minute with only whether you did something lately; viewing as someone sends nothing. New table `user_presence` (migration 179); everyone starts as "Not seen yet". Also fixed: the Team page crashed for anyone whose list included a member with no role (staging has two).
- **Pricing calculator (Engage › Pricing).** Built from Rakesh's Deal Pricing Calculator build spec v1.0 (2026-10-29). An AE types the team mix and implementations a year during a call and sees, on every keystroke, the range to quote for each package (P1 bundle, P2 Ollie, the three P3 modules, the P4 add-on), the setup fee, and which pitch to lead with. Exact fees, hours, price per hour, overage and top-ups, share of capacity and the pool override with its approval badge are marked Internal, and Safe mode hides them for screen-sharing. Capacity, Token and BYOM options, the bundle comparison, quick entry by split, Copy summary for CRM notes and New call are all there. Every number is in `frontend/src/features/pricing/pricing-config.json` (changing it means a deploy); the rules live in one pure module (`pricing.ts`) that the spec's acceptance tests run against. Nothing is saved, sent or logged, and opening the page isn't counted in Feature use. Since 2026-10-29 it also shows the team as a mix bar and a complexity-class scale, a gauge for the share of the client's productive hours, buttons that set the pool to the most hours allowed without approval or with the deal desk, a year-one total (annual fees plus setup, counting the P1 bundle once), and the three options side by side, where clicking one switches to it. Inputs have − and + steppers. The pricing rules are unchanged.
- **Marketing work from Maithili's branch (`maithili-code`, 2026-10-29), brought into the rebuilt CRM.**
  - The 24-hour "no activity yet" reminder on a marketing lead also goes to the account's AE and SDR, and superadmins can be picked as AE or SDR. Both are her classic changes, applied as she wrote them, with her tests; the owner pickers use the same rule.
  - A **Channel** filter on Accounts and Prospects: a channel matches all of its options ("LinkedIn Ads"), and an option only itself ("LinkedIn Ads · Big Book Campaign"). Picking one from the Sales view widens it to everything, since channels are marketing's. `/api/v2/accounts` and `/api/v2/prospects` take `channel`, case-insensitive, older bare values such as "Events" included.
  - Marketing's drill-downs and pickup queue show each lead's **deal stage**, linked to the deal (the deal moved most recently), and the CSV has Deal and Deal stage columns.
  - Every **activity timeline** (prospect, account, deal) has filters for Emails, Calls, LinkedIn, Meetings, Comments and Changes. Emails show who they were from, to and cc, and read in full (a long one folds), and calls link to their recording. The timeline endpoints take `kind`.
  - **The LinkedIn lead sheet** sends its rows to the Lead inbox instead of creating prospects directly: `scripts/google_apps_script/linkedin_leads_to_inbox.gs`, with setup in its header. The leads wait for approval and get the usual routing and the duplicate and test-lead checks, under the channel set on their inbound key. A resent row counts once, and if the CRM is down or the key is wrong, the rows stay blank and go on the next run. 
  - **Her direct route is there too**, for rows that should skip approval: `POST /api/v1/linkedin-leads` with `X-Beacon-Webhook-Secret`, and her script `scripts/google_apps_script/linkedin_leads_to_crm.gs`. Each row becomes an unassigned Marketing Inbound prospect on `LINKEDIN_LEADS_CHANNEL` (LinkedIn Ads · Big Book Campaign), added as `LINKEDIN_LEADS_ACTOR_EMAIL`, with the AI summary as its first comment. A known email is a duplicate, and a row it can't add is kept in `unprocessed_leads` with the reason (admins: `GET /api/v1/linkedin-leads/unprocessed`). Her migration 155 is **migration 180** here, after this branch's 179. Changed from hers: `LINKEDIN_LEADS_EMAIL_TO` is empty by default, so no copy emails the team until production names the recipients, and the email links to `/prospects/<id>`. With no `LINKEDIN_LEADS_SECRET` the route refuses everything, so it is off on staging until a secret is set.
  - A **Channel column** on Accounts and Prospects in the Marketing and Everything views (after ICP fit, and after Account), from her list refresh. The Sales view doesn't offer it. The list rows now carry `marketing_channel`. The rest of her refresh restyled the old app's Account Sourcing and Contacts pages, which the rebuilt CRM replaces.
- **View as, for superadmins.** Superadmins monitor the team, so they aren't asked why when they view as someone; admins still give a reason. Every view is logged either way ("Viewed as Sam Rep", with the reason when there is one).
- **Chrome extension, first version (`frontend/extension`, see its README).** A side panel and a badge on LinkedIn and on company websites.
  - On a LinkedIn profile: whether the person is in the CRM and who owns them, with a warning when a teammate does. One tap logs a LinkedIn step (request sent, InMail, accepted, followed up, meeting booked), the same write as "Log a LinkedIn touch". A profile that isn't on file is matched by name for the rep to confirm ("It's them" saves the profile on the prospect), or added to its account.
  - On a LinkedIn company page, a job post or any company's website: the account, its deal stage and everyone working it; add the company if it's missing (researched like any new account); save the page as a buying signal.
  - Nothing to sign in to: a signed-in CRM tab hands the extension a session of its own (`POST /api/v1/auth/extension/token`, never from view-as), and it renews itself while used. Connecting is in the access log, and edits through it read "Chrome extension" in a prospect's history (`X-Beacon-Client: extension`).
  - It reads only the page the rep is on and acts only on a click: no collecting profiles, no messages or requests sent, no LinkedIn inbox.
  - New reads: `GET /api/v2/extension/person` and `/api/v2/extension/company`, which return the same rows as the CRM's lists. No migration.
  - Since 0.2.0 it opens as a popup from the toolbar icon and the badge, built from the CRM's own components and theme: the CRM's top bar and search, a record header like the prospect and account pages, cards with label and value rows, the CRM's tags, chips and buttons, and the light or dark theme picked in the CRM. Since 0.2.1 there's no side panel at all: the badge opens the same floating popup.
  - 0.2.2, after testing on live LinkedIn: today's profiles have no h1 (the name is an h2 with scrambled classes) and no "Current company" label, and job posts have no h1, so names and job titles now come from the page title, and a profile's headline and current company from its top section's text ("Company · School", else the headline's "@ Company"); the older markup is still read. Signing in and out follows the CRM: an open CRM tab reconnects the extension if it ever loses its session, and signing out of the CRM signs it out (the menu's own sign-out is gone). Checked with a 33-step run against the local CRM and by running the reader on live LinkedIn pages (a profile, a company page, a job post).
  - 0.3.0, company details: on a company's LinkedIn About tab, "Add account" brings in its website, industry, size (the first number of the range, as imports read it), headquarters and overview; on its main page the popup points to the About tab. On a profile whose company isn't in the CRM, one form adds the person and the company together, the company's website taken from a work email, with a link to the company's LinkedIn page for its details. On an existing account's About tab, "Missing in the CRM" fills in only the empty fields (a placeholder domain included, through the classic write that re-matches prospects). Values saved this way are marked "LinkedIn" (`PATCH /api/v2/accounts/{id}?source=linkedin`). The extension only reads a company page the rep opens; it never fetches one itself.
  - The LinkedIn badge can be turned off: the × that shows when you hover over it, or "Show badge on LinkedIn" in the popup's menu, which brings it back. While it's off, nothing on LinkedIn is looked up.
  - Research now leaves hand-edited and LinkedIn values alone (`app/services/field_provenance.py`): ICP research and the account summary no longer overwrite an account's industry, size, headquarters or description once a person set them, which the CRM's "won't overwrite" note already promised. They still fill every empty field.
  - Build with `node extension/build.mjs local|staging|production`. Rolling it out means a private Chrome Web Store listing and a force-install from the Workspace admin console; neither is done yet. Checked end to end in Chromium against the local CRM (sign-in pickup, every badge state, linking a profile, logging a step, saving a signal, signing out).
- **Settings → Connections** (was "Email, calendar & phone"). One list: Gmail, Google Calendar, Send from the CRM, your phone and the Chrome extension, each with its state, what it does, and the one button that fixes it. The first thing to fix starts open, and the summary says what's next. "Send from the CRM" is new: it shows when the Gmail connection is missing the send permission. One Google sign-in covers mail, calendar and sending. The page no longer lists your Gmail twice or explains syncing in a separate card. Integrations & sync starts with **Team connections** for admins and holders of "See team mailboxes": who still has to connect or reconnect, linked to the full list under Team.
- **A budget for everyone's AI together.** `AI_WORKSPACE_LIMIT_USD` (unset by default, no migration) caps all AI spend in a calendar month: Zippy, research, preps, summaries, sequence drafts and the classic app's Claude calls, as `ai_calls` counts them. New work is refused 25 cents short of it, and every model request is checked again, so a run under way stops too. It resets on the 1st. Staging is set to $5 in `values-staging.yaml`; Settings → AI usage shows it. Each person's own limit still applies. Spend outside Claude (treg search) is counted; spend made with a key outside this app is not.
- **AI runs only on a click, and every run is audited.** Nothing researches or prepares on its own. Settings → AI usage lists each research and prep run: who asked, for what, how many searches, and the cost. Runs count toward each person's monthly AI allowance.

## Migrations 152–179

Main's own three come first (152–154: the marketing channel list, marketing owners on shared accounts, and the prospect activity log); production may already be on 154. The rewrite's twenty follow, renumbered after them on 2026-10-28 (they were 152–171 before main took those numbers). Every step only adds things, and existing rows keep their values, except where the last column says otherwise; every new column has a database default.

| # | Adds | Touches existing data |
|---|---|---|
| 152 | (main) the editable marketing channel list | No |
| 153 | (main) separate marketing AE and SDR on shared accounts, and the shared-account marker | See main's release notes |
| 154 | (main) the prospect activity log | Backfills one "Added" entry per prospect |
| 155 | `feature_flags`, `audit_log`, `gtm_audit_row()`, `gtm_bump_version()` | No |
| 156 | `companies.version`, version and audit triggers on `companies` | Every account gets version 1 |
| 157 | `enrichment_runs` | No |
| 158 | the `shell_v2` flag (no longer read) | No |
| 159 | `user_preferences`, `picklists` | No |
| 160 | `contacts.version`, version and audit triggers on `contacts`; prospect enrichment runs | Every prospect gets version 1 |
| 161 | the `prospects_v2` flag (no longer read) | No |
| 162 | audit trigger on `deals`; the `deals_v2` flag (no longer read) | No |
| 163 | `assistant_threads`, `assistant_messages`, `assistant_actions`, `ai_calls`, `ai_settings` | No |
| 164 | `data_room_items`: description, stages, tags, internal, pinned, uses, last_used_at | Knowledge-pool docs and demo recordings start internal |
| 165 | `integration_keys`, `inbound_leads` | No |
| 166 | `lead_routing`; who each accepted lead went to; the pickup reminder's first stage | No |
| 167 | `report_settings`: which version each scheduled report sends (all start on classic), and the pod rosters, seeded from `app/core/pods.py` and the classic call report (who it leaves out of its rows) | No |
| 168 | `email_never_log`: addresses and domains whose email is never logged | No |
| 169 | the FY27 sales plan: plan versions, the people it covers, credit records | No |
| 170 | `notifications.snoozed_until`, `alert_rules` | No |
| 171 | team knowledge sources and their searchable passages | No |
| 172 | named permissions, `user_permissions` (seeded for John, Raghav and Annie), the append-only `access_events` log | Roles keep exactly what they had; the downgrade takes back exactly what it added |
| 173 | sequences rebuilt: versions, step runs, sending settings | Every sequence becomes version 1; enrollments get their version and sender; open step tasks become runs |
| 174 | — | Still-open inbox items of retired alert kinds move to Done (kept, marked read) |
| 175 | `research_briefs`: one row per AI research or prep run (an account, a call, a meeting), with its brief, its sources, what it cost and who asked | No: a new, empty table |
| 176 | Prep notes: `research_briefs` also holds a rep's pasted notes for a call or a meeting (`call_notes`, `meeting_notes`), and removed notes are kept as `removed` | No. Downgrade deletes pasted notes |
| 177 | `meetings.outcome_source`: who logged an outcome, a rep (`manual`) or the job that marks meetings held (`recording`, `stage_move`, `email`) | No: existing outcomes stay unmarked |
| 178 | `feature_uses`: one row per person, page and day it was opened (no foreign keys) | No: a new, empty table |
| 179 | `user_presence`: when each person last had the app open and last did something in it (no foreign keys) | No: a new, empty table |

**Rehearsed on a copy of staging (2026-10-28):** main's 154 with 7,000 prospects of sample data. 154 → 174 took under a second and left every existing table with exactly its rows; 174 → 154 then restored every schema object and every row value. Staging had no sequences, so 173's downgrade still needs a run on real sequence data.

**Rehearse these on a restored copy of production too (PLAN §7.3).** The audit triggers write an `audit_log` row for every change to an account, prospect or deal, from either app; the columns jobs rewrite constantly are left out. Measure two things there:
- how long the nightly jobs take with the triggers on;
- how fast `audit_log` grows.

The `ALTER TABLE … ADD COLUMN … DEFAULT` steps on `companies` and `contacts` are metadata-only on Postgres 17.

## Feature flags

- None the app reads. The `shell_v2`, `accounts_v2`, `prospects_v2` and `deals_v2` rows exist, but the classic screens they switched between are deleted, so everything is live for everyone.

## Settings and environment

| Setting | Default | Effect |
|---|---|---|
| `ZIPPY_MODEL` | `claude-haiku-5-5` | Zippy's model (chosen by a live A/B against Sonnet 5.5) |
| `ZIPPY_EFFORT` | `medium` | How hard Zippy thinks; debrief starters go one level higher |

Zippy reads the existing `ANTHROPIC_API_KEY` / `CLAUDE_API_KEY`. Admins set the company context and a per-person monthly limit in Settings → AI usage, with no deploy.

Nothing changed in the Helm charts, the Dockerfiles or `requirements.txt`.
- **Frontend packages:**
  - added: Radix primitives, TanStack Query and Table, cmdk, sonner, react-hook-form, class-variance-authority, clsx and tailwind-merge;
  - removed: TipTap and DOMPurify;
  - dev tools: orval and msw replace openapi-typescript.
- **CI:** the backend job gets a Postgres service for `tests/gtm`, and the lint cap drops to 6.

## Paid services

- **Claude:**
  - Zippy costs about $0.003 an answer.
  - A Zippy document costs $0.05–0.25 and is made only on a click; its card shows the cost.
  - The sales brief and each AI email draft are one call each.
  - Every call is in Settings → AI usage.
- **Claude research and prep** (Haiku 5.5) run only on a click. Measured live on Appian with search through treg: account research about $0.04 (10 searches, 5 pages read), meeting prep about $0.02, call prep about $0.01. With Anthropic's web search ($10 per 1,000 searches) instead: $0.37, $0.19 and $0.02. Every model call and every paid web call is logged with its cost and counts toward the monthly allowance. The buttons still quote the Opus prices ($1, $0.50, $0.30).
- **treg.to** (research's web searches): a prepaid team balance, charged per call at the provider's price; no call may cost more than $0.01. If the balance runs out or the token is refused, research goes on without the web and logs a warning, so keep auto top-up on. Staging uses the owner's personal token; production needs a team token (`secrets.tregToken`).
- **Apollo and Hunter** run only on a click that says so. Research with AI uses neither. Enriching more than one account asks first and says how many Apollo credits it can use.

## Numbers that change

- The classic fixes above change these counts: meetings held, call levels, red alerts, deal-size checks and spilled pipeline.
- In Sales Analytics:
  - win rate uses each stage's `counts_as_lost` / `lost_after_qualified` flags;
  - the lists behind each number now equal it;
  - a region filter means where the work happened.
- **Scheduled reports, rebuilt (owner decisions, 2026-10-27).** Nothing changes until someone switches a report on in Settings → Reports, which first shows the classic and rebuilt numbers side by side for the same period, with the rebuilt email. The classic jobs still decide when a report goes, to whom, the send claims, the non-production allowlist and Gmail delivery; once switched they send the rebuilt email, and fall back to the classic one if it fails. Its first two weeks of emails explain what changed.
  - **Pod call reports (US and India):**
    - Calls are read from the disposition stored when they're logged, so renaming a disposition changes nothing.
    - Connected, voicemail, no answer and no outcome add up to the calls; a callback counts as connected. Rejected is gone (it was always 0 for hand-logged calls).
    - Booked counts prospects booked on a call, each once (it counted booked calls). Talk time counts finished recordings only.
    - The usual-day check uses the five weekdays before, on daily reports only.
    - New: team totals, connected calls against the weekly target in red, amber or green, each booked prospect's meeting (never a cancelled or moved one), and links into the app.
    - The India email no longer says "US Pod", and previews no longer write deal links.
  - **Team activity report:** Aircall calls count (only hand-logged calls did). It adds WhatsApp, prospects booked on a call, and connected calls, emails and bookings against the weekly targets. Anyone on a pod roster is listed too, and sends from addresses linked to nobody show as a total. Emails are counted as before.
  - **Weekly CRM digest:**
    - Stage moves are net per live deal: no creations, no A → B → A, no prospect-pipeline or deleted deals. Won and lost come first.
    - Flagged accounts appear once, while still flagged; deleted and merged accounts are left out.
    - Prospects marked DND come from the audit trail; the classic section was always empty. Imports say what kind they were.
  - On local data for 19–25 Oct: team activity calls 797 → 861 (the Aircall calls), digest stage-move rows 86 → 74. The pod numbers for 26 and 27 Oct match classic.
  - A new read-only `GET /api/v1/sales-reports/team-activity-report` gives the classic numbers for the comparison; admins only.
- **Email, from connected mailboxes only.** No new `gmail_sync` (Zippy CC) rows arrive; anyone who relied on CC'ing Zippy without connecting their Gmail stops being counted until they connect (Settings → Team → Team mailboxes shows who). Replies to email sent from a rep's own mailbox now count as replies, so reply counts rise. CRM-sent emails stop being counted twice. Drafts and newsletters stop being logged.

- **Engagement** is no longer the classic board's: the parity test now holds the rebuilt rules instead.
  - **Needs attention** now includes a client waiting on our reply, and no longer flags a deal with no touch for 14 days if a meeting is booked.
  - **The activity filter and "No touch in 14 days"** read real touches only: notes, opens, clicks and system rows don't count.
  - **Deals at risk** adds "Waiting on our reply".
  - **Meetings** linked to a deal's stakeholders now count for that deal, even when the calendar couldn't link them to it.

## Not in this branch

- **Classic backend routes are not deleted.**
  - [rewrite/research/classic-callers.md](rewrite/research/classic-callers.md) lists every route with its callers: 170 have no caller in this repo.
  - PLAN §7.4 deletes a module's routes only after its pilot is signed off. Before deleting one, check two weeks of production access logs.
- **Phase 5 long tail:** pages to manage custom demos and sales resources. Classic showed neither.
- **The classic pre-meeting intel email still runs.** A Celery beat job writes it and emails reps. It has three bugs:
  - it can attach another account's tl;dv transcript to a brief and that email;
  - it searches for another product's competitors;
  - its battlecards are always empty (it reads the wrong column).

  The new meeting prep doesn't replace that email yet. Pointing the job at it, or fixing the leak, is the owner's call.
- **The persona picklist is from the HR-tech era:** Beacon's real buyers (heads of professional services, implementation and onboarding) are often "unknown". Call and meeting prep don't depend on it.
- **The account and prospect lists' "Last touch" column** still reads raw activity rows, not the engagement rules.
- **Battlecards** are redesigned and partly built, and parked on the local branch `claude/battlecards-wip` until the owner picks them up again; nothing of them is in this branch.
- **Dropped by the owner (2026-10-27):** angel-investor mapping and the execution tracker. Their classic routes go when the classic backend does.
- **Lead inbox senders:** nothing posts to `POST /api/v2/intake/leads` yet. The website form handler (the external Netlify app) and a LinkedIn Lead Gen bridge each need a key from Settings → Integrations.
- **Lead routing, decided 2026-10-27 and built:**
  - Annie approves leads.
  - A lead goes to whoever already works its account; otherwise it rotates by the account's country, with US-only reps (Mahesh, Dyuthith) skipping accounts outside the US.
  - Picked up means the rep's own first call, email, LinkedIn or WhatsApp message, within 4 working hours of their own hours; then the rep is reminded and, a working hour later, Annie.
  - John sets all of it in Settings → Lead routing. The pickup rule replaces the classic 24-hour reminder only once he switches it on.
- **From the 2026-10-28 reviews, left for later:**
  - accepting an inbox lead onto a regular or shared account adds a plain sales prospect, while Add lead marks it and shares the account (main's rule): the owner decides which;
  - a shared account's marketing AE and SDR get their edit tools on the account page, not yet in the Accounts list;
  - History pairs the two logs' rows by database transaction, which a restored dump renumbers: after a restore, older entries lose their "via" tag;
  - nobody's name is kept for a channel-list edit (main kept none either).
- **From the CRM-wide bug sweep (2026-10-28), owner decisions:**
  - closing a deal in a stage other than Won or Lost drops its close reason (classic `_normalize_close_reason`), though Settings can require one;
  - an AE can still mark a lapsed first meeting qualified, earning SDR points the screen says it no longer earns;
  - anyone enrolling can send from a teammate's Gmail ("each person's SDR or AE"): confirm that's intended;
  - "Claim as SDR/AE" never claims an empty slot (the classic bulk assign skips prospects the rep doesn't own);
  - any signed-in user can email themselves the team activity report's test send.
- **Also found, not yet fixed:** a sequence step left "sending" by a worker crash, or a run with no sender, waits forever with no alert; forecast totals add deals across currencies (as classic does); accepting a lead can half-fail and create a second prospect on retry; a Zippy turn that errors rolls back its cost log and cards, and a second tab can apply an applied card again.
- **Owner decisions still open:**
  - a lifecycle/MQL model, and an MQL deal per account or per person;
  - a pickup clock for leads that land in an account a rep already owns (classic never had one there);
  - the PLAN §10 questions, such as the two deal date fields.

## Deploy plan (only on the owner's instruction)

1. **Build.** Build both images from one commit of this branch, after the merges above, in a clean worktree of that commit (`git worktree add --detach`). A working tree would bake in untracked local files and other work in progress. Check the live image's contents, not just its tag; FE and BE have shipped from different trees before.
2. **Staging.**
   - Staging runs the repo's `helm/beacon-crm` chart: pass `values-staging.yaml` and the staging secrets files (the signing one carries the Claude key and the treg token), and set all five workloads' images (the crm-deployment skill has the command). Alembic goes to 179: from 154 when the database already has main's migrations, otherwise from 151.
   - Staging is shared: whoever deploys main there next needs it rolled back first (step 6).
   - Smoke-test the flows in WHATS_NEW.md.
3. **Rehearsal.** Done on a staging copy (see Migrations). On a restored production copy, record timings, `audit_log` growth and record counts, and round-trip 173 on real sequences.
4. **Production.**
   - Take a fresh `pg_dump -Fc`, restore it and check it.
   - Upgrade the same way as staging.
   - Compare record counts before and after, and check the logs for errors.
5. **Pilot.** There's no per-person switch any more: the classic screens are deleted, so a release reaches everyone at once. Pilot on staging with the owner and two or three reps first (PLAN §7.4 step 4).
6. **Rollback.**
   - **Downgrade first, then redeploy.** The backend's start-up step runs `alembic upgrade head`, and a build that doesn't know revision 174 stops there on a database at 174. Redeploying an older image alone leaves the backend unable to start.
   - From the rewrite's image, run `alembic downgrade 154` (`151` where main's three never ran), then redeploy the previous images (`crmfixes2` on production: backend and frontend `v0.261026-0987804-crmfixes2`).
   - The downgrade drops the rewrite's tables, and with them everything written only there since the deploy: change history, alert rules, sequence versions and runs, Zippy threads.
   - Don't run an older build on the new schema instead: 173 changed existing sequence steps, which that build's sequence runner can't read.
