# CRM rewrite — release notes and deploy plan (2026-10)

Branch `claude/rewrite-impl`, built on `claude/crm-fixes` at c044107. Production runs that branch's 0987804 build (`crmfixes2`, Helm revision 256). The rewrite is 613386b..HEAD; the plan it follows is [rewrite/PLAN.md](rewrite/PLAN.md). For the team's view of what changed, see [rewrite/WHATS_NEW.md](rewrite/WHATS_NEW.md).

## Status

- **Local only.** Not pushed, not on staging, not on production. Each deploy needs the owner's explicit go-ahead (CLAUDE.md, Production safety).
- **Merge order:** `claude/prod-capture-2026-10-26` and `claude/crm-fixes` reach `main` first; another session owns both. This branch goes on top of them.

Verification on 2026-10-28, local Docker stack, after main was merged in:
- **Backend:** 1,850 tests pass, 3 skipped: the classic suite (1,527) plus `tests/gtm` (323) on a real Postgres migrated through the whole chain. `ruff check` is clean.
- **Frontend:** `tsc` is clean, 289 vitest tests pass, and the build is OK. ESLint has 0 errors and 1 warning.
- **Migrations:** rehearsed up and back down on a copy of staging's database (see Migrations).
- **Review:** two independent reviews of the merge, the migrations and main's ported rules; every finding that changes behaviour is fixed, and the rest are listed under Not in this branch.
- **Browser:** each module was checked against local data at desktop and 375 px.
- **Zippy:** tested live on Haiku 5.5; the whole test spent about $0.17 of Claude.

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

## Migrations 152–174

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

## Not in this branch

- **Classic backend routes are not deleted.**
  - [rewrite/research/classic-callers.md](rewrite/research/classic-callers.md) lists every route with its callers: 170 have no caller in this repo.
  - PLAN §7.4 deletes a module's routes only after its pilot is signed off. Before deleting one, check two weeks of production access logs.
- **Phase 5 long tail:** pages to manage custom demos and sales resources. Classic showed neither.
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
   - Staging runs the repo's `helm/beacon-crm` chart: pass `values-staging.yaml` and the staging secrets file, and set all five workloads' images (the crm-deployment skill has the command). Alembic goes to 174: from 154 when the database already has main's migrations, otherwise from 151.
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
