# Enhancements session: hand-over

Branch `claude/enhancements-0deb95`. Written 3 Nov 2026 for the session that carries on from the sha the CRM Agent was given. Everything below is in the repo or in this note, so you don't need the old transcript. No secret values are in it.

## 1. Who asked for what

- **The CRM Agent** (coordinator) started this session on Rakesh's behalf. It passes on Rakesh's decisions and the specs, and it merges and deploys. Its entries are requirements, not approvals: if an entry goes beyond its spec text, or two specs conflict, ask it before assuming.
- **Standing rules** from the original brief:
  - Commit only on this branch, adding files by name (never `git add -A`).
  - Each commit message is one plain sentence ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  - **Never push to main, deploy, write to production, or start anything that spends credits.** Read-only production checks are allowed (`prodq.sh`-style: a read-only SELECT session).
  - Don't edit the handoff doc; the CRM Agent keeps it. Don't touch the workspace zone setting used for tonight's emails.
  - Clean-up tools are a dry run by default; `--apply` and any requeue wait for Rakesh's own word.
  - Don't rewrite history up to `546ec3c9`.
  - A migration or setting needs Rakesh's own `Deploy <sha> to prod` line, per commit.
  - Repo limits: `gtm/` files at most 400 lines (`gtm/modules/sourcing/runs.py` is exactly 400, so add nothing to it); `.tsx` files at most 300 lines (eslint `max-lines`, blanks and comments skipped).
  - Rakesh confirmed "Leave it" on correcting migration 233's What's new SDR wording on main.
- **Where the specs are**:
  - Handoff log Google Doc: `1Zgvf9hVEJ0ymXwKBuMh9EylWetDsq_R9caDBzrlpQR4` (entries timed 2026-11-02 21:45, 22:00, 22:30 are the Watchtower and Studio contracts). `1OEbGo...` is spec 40, not the handoff.
  - The spec doc with section 47 (v4.15 to v4.19): ask the CRM Agent for its ID. The section's content is summarised in section 4 below.
  - Sections done earlier in this session: 42 (Watchtower card), 45 and 45.5 (deal and account owners), and the Signado webhook (items 1 to 8).

## 2. Commits on the branch (newest first), and migrations

| Commit | What it does | Migration |
|---|---|---|
| `e12ceaa9` | **B10 test mode**: admins inject a known set of posts (`POST /api/v1/linkedin/competitor-watch/results` with `test=true`, admin token only, or the Test mode card's JSON upload). Test posts and their items are marked, hidden unless "Show test items" is on in My day, never make intent signals, stay out of the real digest, and archive in one click (`archived_at`, items closed as `archived`, nothing deleted). A test digest goes to Rakesh alone. | 242 |
| `11a359bd` | **B8**: posts routed `sourcing` (unknown company) go to the Sourcing 3 workflow as signals. Caps: 20 accounts a day (Rakesh's day, `America/Los_Angeles`), a domain once in 90 days, 8 signals per account. One run at a time; test posts make a test run only when no real posts wait. When Annie approves an account and it has an owner, the post becomes the owner's first Engage item (`app/tasks/sourcing.py::sync_assignments`). A "Why now:" line leads the review card's Latest signals. `ingest.py` takes each account's own motion when a run has none. | 241 |
| `9aabb574` | **B6 + B7**: routing from sorted posts, Rakesh's Thought leadership list (at most 15 shown, competitor-present first, kept today and tomorrow, then expired), a positive intent signal on the account, the weekly Market intel digest, What's new and three simulations. Competitor customers are always a positive signal; no negative rule exists anywhere. | 240 |
| `77d43b4b` | **B4 + B5**: CRM match of the author; sorting posts 15 at a time through the Intent Tracking Agent (`intent.agent_direct`), with errors and unanswered posts kept and retried (5 tries, never dropped). Sorting has its own switch on the watch list card and starts **off**. Callback endpoint `POST /api/v1/studio/post-results` (service token). Celery beat `linkedin-posts-tick` every 60 s. | 239 |
| `e0f65df2` | **B1, B2, B3, B9** and the 47.6 ordering: the LinkedIn watch list card (admins), Watchtower's competitor-watch and engage-check routes, the post store, My day's Engage on LinkedIn. | 238 |
| `6f8a928b` | Renumbered the Signado migration 236 to 237. | |
| `150e484f` and before | Blocked wordings 0.3.4 and 0.3.5 (`outreach/delivery.py`); Signado webhook with replay tool (`0a224749`, now migration 237); deal and account owners (`546ec3c9`, migration 235); Watchtower card (`efa92db1`, migration 234). | |

Migration chain: 235 (v4.3-same-owner), **236 is MEDDPICC's `236_meddpicc_levels.py`** (comes from main), 237 Signado, 238 LinkedIn watch, 239 match and classify, 240 routing, 241 sourcing, 242 test mode. The range given to this session is 237 to 249; **next free is 243**. Partnerships starts at 250.

The release row `v4.3-watch-list` (created in 238, extended in 240, 241 and 242) is the one What's new for section 47: notes for `ae`, `sdr`, `admin` and `annie`.

## 3. What's left

1. **Merge `origin/main`** (was `dd411db8` when last seen: it has the real `236_meddpicc_levels.py` and a `kombu==5.6.2` pin). Then check `alembic heads` shows one head at 242 and the chain runs 235 → 236 → 237 → ... → 242. My working copy has an **untracked** copy of 236 copied from the `claude/meddpicc-flow-74fffb` branch, only so the chain tests would run; it was never committed. Delete it before merging so it can't clash. In a worktree, merge with the app's `sync_with_base_branch` tool if you have it.
2. **Run the full suites on the VM.** Not done here. See the gotchas.
3. **An Annie simulation** for the "Why now" line is not built. Annie has a What's new note but no simulation: the screen is the existing Account Research queue, a one-line change. The CRM Agent's rule is a note and a simulation per role that sees something new; ask it whether a simulation is wanted.
4. **Held until Rakesh's GO (47.10 test):** switching sorting on, pasting the `sourcing.signals` webhook, and anything that classifies or runs sourcing. Don't start those.
5. **Deferred, not to be built:** the Partnerships version of this flow (spec 47.7), about a week after the Partnerships workspace (46) is live. A partner already partnering with a competitor stays a **negative** signal (v4.17); that is the Partner Intent agent's, not this flow's.
6. **Queued earlier, still not started:** the Settings search across inner content; the A/B/competitor-watch extras from earlier briefs, now reshaped by section 47.
7. **Rule-based "A" (Signado engage items) is not wanted.** Engage items come only from B6 routing. Signado deliveries go through the same post store and classifier.

## 4. Section 47, in short (what the code implements)

- **Sources**: Watchtower competitor watching and Signado deliveries, one `linkedin_post` row per post (deduped on post id, else author URL plus a text hash), with every engagement in `post_engagement`. A profile's first read, and anything it commented on before it was added, is a **baseline**: stored and used in the digest, never an item.
- **Categories and routes** (the agent returns these): `high_intent` (hiring for PS/implementation, new buying leader, stated pain, a competitor engaging at our account, a company using a competitor's product), `warm_up`, `thought_leadership`, `market_intel`, `ignore`. Routes: `account_owner`, `ae_sdr`, `sdr_only` (manager level and below: the SDR alone), `rakesh`, `intel_digest`, `sourcing`, `ignore`.
- **Deal risk**: sub_type `competitor_engagement` with a watched **competitor's** comment (`competitor_comment`/`competitor_reaction`) on a post at a client, open deal or qualified account. An influencer's comment never makes deal risk (47.8). Deal risk sorts first, then high intent, then warm-ups.
- **CRM match statuses** (`gtm/modules/linkedin_watch/match.py`): `client` (a live closed-won deal), `qualified` (qualified_lead through msa_review), `open_deal` (reprospect, demo_scheduled, demo_done), `backlog`, `not_a_fit`, `in_research`, `competitor`; null when the company is unknown.
- **The 27-post reference test** (47.6) and the end-to-end plan T0 to T11 (47.10) are the acceptance run Claude does after deploy, with Rakesh's GO for the steps that spend credits.

## 5. The contracts with Claude (handoff log)

**Competitor watch (Watchtower 0.3.5)**, once a day in working hours:
- `GET /api/v1/linkedin/competitor-watch` returns `{profiles:[{id, profile_url, name, last_post_url, last_post_id}]}` (at most 10). Only the chosen reader's Watchtower gets any; everyone else gets an empty list.
- `POST /api/v1/linkedin/competitor-watch/results` takes `{profile_id, profile_url, status, checked_at, posts:[{post_url, post_id, post_author_name, post_author_url, post_author_headline, post_author_company, post_text_snippet, competitor_comment_snippet, post_age, comment_age, seen_at}]}`, newest first. `post_url` is `https://www.linkedin.com/feed/update/urn:li:<activity|ugcPost>:<id>/`. `test: true` is the CRM's own addition for B10.

**Engage checks**, every 2 hours in working hours:
- `GET /api/v1/linkedin/engage-checks` returns `{items:[{id, kind: post|profile, post_url, person_url, created_at}]}`.
- `POST /api/v1/linkedin/engage-checks/ack` takes `{results:[{id, found, checked_at, evidence:{type: comment|reaction, match: post_id|author|author_fallback, post_url, post_author_url, comment_snippet, age}}]}`.
- A post item closes on a `post_id` match, or on `author_fallback` only when the comment is newer than the item (from `age`, with a day of slack, as LinkedIn only shows ages like "3d"). A profile item closes on any comment or reaction after `created_at`, with a day of slack. Watchtower records when it first sees each reaction; its first check is a baseline.

**Blocked wordings**: 0.3.4 says "LinkedIn asks for their email to connect", "note is N characters; LinkedIn allows 300" and "LinkedIn won't allow a note on this account right now"; 0.3.5 says "note too long: N characters; LinkedIn allows 300" and "note limit reached: LinkedIn won't allow a note on this account right now". The CRM accepts both (matching "email", "characters"/"too long"/"long", and "won't allow a note"/"limit").

**Studio**:
- Intent Tracking Agent, POSTS mode: slot `intent.agent_direct`, agent `6ae4e67b4a4c3b2d7ffa896a` (already in the slots table since migration 184 and **enabled**, used by "Check intent now", so it can't be the on/off switch). Query is `"POSTS: "` plus JSON `{posts:[{post_id, post_url, post_author_name, post_author_url, post_author_headline, post_author_company, post_text_snippet, post_age, engaged_by:[{name, company, kind, comment_snippet}], crm_match:{company_id, company, domain, status, deal_stage, ae, sdr} or null}], competitors:[...], today}`, up to 15 posts. Per post it answers `{post_id, category, sub_type, seniority, route, priority 1-5, company:{name, domain_guess}, why, engage_angle, competitor_present, competitor_customer}`. The CRM sends the post's own UUID as `post_id`, and falls back to `post_url`.
- Sourcing 3 (signal accounts): slot `sourcing.signals`, workflow `6ae977133b3f545cf6896ff5`, webhook pasted by Rakesh after deploy (the slot is seeded without one, so nothing is sent before). Input `data: {crm_run_id, run_type:"signals", accounts:[{domain, company_name, signals:[{id, person, title, action: commented|reacted|posted|engaged_competitor_post|other, post_text, post_url, source: signado|watchtower|competitor_watch, signado_score, signado_reason, at}], past_context}]}`, at most 20 accounts and 8 signals each. Output is the Sourcing 1 envelope with `motion: "SIGNALS"`; qualified Targets carry motion M1, M2 or M4 and go to that queue; M3 Targets come back in `cross_routed` for the partner queue; evidence objects add `why_now` and `signal_ids`. The run fails only when nothing could be researched; zero Targets is normal.

## 6. Decisions made, and what Rakesh confirmed

- "Yes, build it all" for section 47: B1 to B10 approved, built in 47.9's order, each its own commit. No rule-based A.
- Sorting is its own switch (`linkedin_watch_settings.classify_on`, default off), because the shared slot is already enabled in production. Nothing calls the agent until Rakesh says go.
- **My interpretation of "at most 15 a day"** for Rakesh's list: at most 15 open items shown at once, ordered competitor-present first, then priority, then newest. An item lives today and tomorrow (Rakesh's zone), then expires; nothing is deleted. If Rakesh meant 15 per calendar day however many he finishes, this needs changing in `engage.mine`.
- **The weekly digest** goes Monday from 08:00 to midnight Pacific, once a week, and a missed Monday is **not** made up on Tuesday (so a deploy mid-week never sends a surprise digest). It goes through a notification rule `market_intel` (event `linkedin.market_intel`) to rakesh@beacon.li and raghav@beacon.li (emails read-only from production). No chat space is attached; an admin can add one in Settings → Notifications.
- Test posts make **no intent signals**, so T5 ("Teciem's intent timeline has the new signal") can't pass on test data alone. Ask the CRM Agent how it wants T5 run.
- The old `v4.3-watch-list` release row was updated in place (not a new release) so admins see one What's new.
- Watch list: at most 10 active (an 11th is refused), Remove archives and never deletes, adding a removed profile's address again restores the same row with a baseline read, pause and resume reset the read position, the reader defaults to Rakesh and is stale after 2 days without a report.
- The card sits in Settings → Agents & Workflows, admin only, not a new Settings section (that would have broken the 300-line limit in `sections.ts`).
- A competitor staff member's posts make no item for anyone. Engage buttons are Open profile and Write comment only (Rakesh's list: Open post and Write comment). The CRM never posts a comment.

## 7. Where things are

- Backend module: `gtm/modules/linkedin_watch/` (`watchlist`, `posts`, `match`, `classify`, `route`, `engage`, `digest`, `signals_run`, `testmode`, `tick`, `api`, `schemas`, `models`, `vocabulary`). Legacy routes for Watchtower: `app/api/v1/endpoints/linkedin_send.py`. Callback: `app/api/v1/endpoints/studio_results.py`. Beat task: `app/tasks/linkedin_posts.py`.
- Frontend: `frontend/src/features/myday/EngageOnLinkedIn.tsx`, `frontend/src/features/settings/workspace/watchlist/` (`WatchListCard`, `WatchProfileDialog`, `TestModeCard`), generated client under `frontend/src/shared/api/generated/linkedin-watch/`.
- Simulations: `frontend/training/simulations/` `rep-engage-on-linkedin`, `admin-thought-leadership`, `admin-linkedin-watch-list`.
- Tests: `tests/gtm/test_gtm_linkedin_{watch,classify,routing,sourcing,testmode}.py`, plus the two rule counts in `test_gtm_notifications.py` (now 30 rules).
- Report with screenshots (CRM Agent's notes folder): `section-47-report.md`, `s47-*.jpg`. Not part of the repo.

## 8. Tests, and the gotchas

Run backend tests in the backend container with this branch mounted read-only (the repo's `docker compose run --no-deps -T -v <worktree>/gtm:/app/gtm:ro ...`), `cd /app`, and:

```
export PYTHONDONTWRITEBYTECODE=1 APOLLO_API_KEY= CLAUDE_API_KEY= HUNTER_API_KEY= GTM_TEST_DATABASE_URL="${DATABASE_URL%/*}/postgres"
ruff check app gtm alembic tests --output-format=concise --no-cache
pytest -q tests -p no:warnings --tb=short -p no:cacheprovider
alembic heads
```

Frontend (node 22 on PATH): `cd frontend && npx tsc --noEmit -p tsconfig.json && npx eslint src && npx vitest run`. After a backend API change: `python -m gtm.tools.export_openapi > frontend/src/shared/api/openapi.json` (run the export **unfiltered**: piping its output through `grep` for "Created" lines corrupts the JSON), then `npm run -s api:generate`.

State at the last checks (all targeted, on this branch before any merge with main): 105 backend tests passed across the watch, classify, routing, sourcing, test-mode, notifications and training files; the sourcing and Studio suites passed at B8 (311 with the LinkedIn files); frontend 379 passed in the training, My day and Settings folders, with `tsc` clean and eslint at 0 errors. **The full backend and full frontend suites have not been run on the final commit; run both on the VM.**

Gotchas:
- **The full backend suite gets OOM-killed** on the Mac when another session runs its suite at the same time (the output just stops, with no summary line). Run it alone, or in halves (`tests/gtm` and the rest).
- **Scratch migrations need both `DATABASE_URL` and `SYNC_DATABASE_URL`** overridden. Alembic reads `SYNC_DATABASE_URL`; override only one and a "scratch" check migrates the shared `beacon_crm`. Production's local copy `beacon_crm` is at 229 and must stay there. The chain was run 229 → 242 on a throwaway copy, and 241 and 242 up, down and up.
- Each test runs in a rolled-back transaction, so migration seeds (the 10 watch profiles, the `market_intel` rule, the slots) exist in every test. The test fixtures also give **every workflow slot a webhook**, so a test about "no webhook" must clear it first.
- Test timestamps: the suite's `NOW` in `test_gtm_linkedin_watch.py` is today plus an hour; tests that depend on order give posts distinct `first_seen_at`.
- `NULLS NOT DISTINCT` on `engage_item (post_ref, company_id, user_id)` needs Postgres 15 or newer (16 locally, 17.5 in production).
- `StudioRunRecord` has a unique index on active `(motion, is_test)`; Sourcing 3 runs use `motion=None` so they never block a normal run.
- Radix menus need a dispatched PointerEvent to open in the browser tool; the local view used a side backend container on port 8301 and Vite on 5301 (`.claude/launch.json`, `enhancements-view`).

## 9. Production rules, again

No push to main. No deploy. No production writes. No credits spent (no classification, no sourcing run, no Studio calls from here). Read-only production checks are fine. A deploy that carries a migration needs Rakesh's own `Deploy <sha> to prod` line, and that is for the deploy session, not this branch. After each deploy the CRM Agent lists what's live and where Rakesh can check each change.
