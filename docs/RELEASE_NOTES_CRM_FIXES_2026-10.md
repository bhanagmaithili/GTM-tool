# CRM fixes — release notes and deploy runbook (2026-10)

Branch `claude/crm-fixes` (based on `main` 83c6ec5). Built from the
2026-10-23 review: security, data-loss, workflow, reporting, sync and UI
fixes, with a failing test written first for each backend fix.

Verification on the merged branch: ruff clean (now also gating F401/F541);
backend 1,514 tests pass; frontend tsc clean, 258 vitest tests, build OK,
ESLint 0 errors (warnings ratcheted at 227 in CI); `pip-audit` and
`npm audit --omit=dev` clean; local Docker stack smoke-tested in a browser at
desktop and 375 px (no JS errors, CSP violations or failed API calls).

## Before deploying — blocker

Production currently runs builds that are **not in git**. The frontend is
`gtm-fe:…-mktinbound1` (a marketing-inbound feature). Since 2026-10-26 the
backend, workers and beat (prod and staging) run
`gtm-be:v0.261026-83c6ec5-podroster1`: further unpublished changes on top of
the marketing-inbound backend, still carrying its migrations 147–151 (that
deploy's migration step found nothing to apply). Land that source on `main`
first and merge this branch on top of it. Expect
conflicts in the files both touched (account sourcing, assignments, contacts,
deals, events, router, celery_app, the company/contact/notification/settings
models, the contact repository, account_assignment_notify,
account_sourcing_tabular). Deploying this branch without it fails at the
migration step (the database is ahead of the code).

This branch adds **no** Alembic migrations.

## What users will notice

- Zippy proposes deal/task changes as a card with Confirm / Cancel; nothing
  changes until Confirm. It never dials when an old chat is reopened.
- Calls: a one-time recording-consent notice per browser; Save waits for an
  in-progress recording to upload instead of dropping it.
- Do-not-contact / not-interested / meeting-booked prospects are skipped by
  every Instantly launch and taken out of their campaigns one lead at a time
  (campaigns are no longer paused). Parking an account does the same for its
  prospects and ends their sequences.
- "Import from CRM" (ClickUp) no longer deletes native deals; its default is
  non-destructive.
- "Clear Workspace" / "Clear Account Sourcing" moved to Settings → Danger zone
  (admin only, typed confirmation).
- Session expiry shows a "sign in again" prompt instead of redirecting and
  losing typed work. Sign-in errors show on the login page.
- Reports: no more duplicate sends. Team Activity Report numbers change:
  Instantly/Replied emails are attributed (no longer 0), Manual Email no
  longer counts received mail or CC copies, "callback" counts as connected.
  Sales Analytics charts use the workspace timezone; "All" means 3 years.
- Pipeline totals are per currency; the Prospects table keeps Call/Email in
  view; the phone layout has a 4-tab bottom nav plus More, a one-row header,
  and drawers above the nav.
- Tasks: the workspace list returns the newest 200 closed tasks per page
  ("Load older" fetches more).
- Drive knowledge indexing runs in the background ("Indexing started…").

## Settings and environment

New (all safe at their defaults):

| Setting | Default | Effect |
|---|---|---|
| `ALLOWED_EMAIL_DOMAINS` | empty → production falls back to `beacon.li` | Who may sign in |
| `SUPERADMIN_EMAILS` | today's two owners | Always-superadmin accounts |
| `TOKEN_ENCRYPTION_KEY` | empty (plaintext) | Fernet key(s) for stored Google tokens |
| `DB_ECHO` | false | SQL logging (parameters hidden) |
| `REQUIRE_WEBHOOK_SECRETS` | false | Reject webhooks whose secret is unset |
| `TLDV_/FIREFLIES_/RB2B_WEBHOOK_SECRET` | empty | Shared secret (`?secret=` or header) |
| `AIRCALL_WEBHOOK_SECRET` | empty | Now means Aircall's own webhook token |
| `AE_MEETING_REMINDER_NONPROD_CHAT_SPACES` | empty | Chat spaces non-prod may post to |
| `KNOWLEDGE_MAX_FILE_BYTES` / `_MEDIA_BYTES` / `_MEDIA_MINUTES` | 25 MiB / 200 MiB / 90 | Drive indexing limits |
| `OPENAI_TRANSCRIPTION_MODEL` | whisper-1 | Transcription model |
| `WEEKLY_DIGEST_DEFAULT_RECIPIENTS`, `TEAM_ACTIVITY_REPORT_DEFAULT_RECIPIENTS`, `REPORT_NONPROD_DEFAULT_RECIPIENTS` | today's lists | Report defaults |

## Ops steps after deploy

1. **Webhooks.** Set `INSTANTLY_WEBHOOK_SECRET` and restart the backend (it
   patches the existing Instantly hooks); put Aircall's dashboard token in
   `AIRCALL_WEBHOOK_SECRET`; set the tl;dv / Fireflies / RB2B secrets and
   append `?secret=<url-encoded>` to their webhook URLs. When the logs stop
   showing "UNVERIFIED", set `REQUIRE_WEBHOOK_SECRETS=true`.
2. **Sign-in.** Optionally set `ALLOWED_EMAIL_DOMAINS=beacon.li` explicitly.
   Sign-in now needs Redis (one-time code exchange). Test sign-in from the
   installed iOS/Android home-screen app once.
3. **Token encryption (optional).** Set `TOKEN_ENCRYPTION_KEY` to the same
   value on backend, worker and beat at the same time; never remove it once
   rows are encrypted; rotate by prepending a new key.
4. **Knowledge index.** Run a forced admin reindex, and ask reps to
   force-reindex their folders (moves vectors to scoped ids). Indexing uses a
   default-queue worker slot for up to ~55 min per run.
5. **Beat.** The beat Deployment now uses `strategy: Recreate`; if `kubectl`
   rejects a leftover `rollingUpdate` block, delete it. After both RecoTap
   schedules have run once, the old `app.tasks.recotap.sync_recotap`
   job_health row can be deleted.
6. **Instantly.** Verify the new per-lead calls against a test lead
   (`POST /leads/list` search, `DELETE /leads/{id}`, block-list add);
   failures are only logged.
7. **Staging.** Rotate staging's placeholder `JWT_SECRET` / `SECRET_KEY`.
8. The first scheduler run dismisses hidden legacy cadence tasks, so Tasks
   badge counts drop — expected.

## Deliberately unchanged (owner decisions)

Open team access stays: anyone can edit/delete any meeting, run RecoTap
refresh/push, hard-delete any prospect, or complete another rep's sequence
tasks; beaconli.com / beaconli.co identities still auto-link to beacon.li.

## Follow-ups not in this branch

- Migrations (need the prod-only migrations in git first): partial unique
  index for one open cadence task per enrollment; sequence archiving instead
  of refusing deletes; de-duplicate `outreach_sequences` + unique
  `contact_id`; unique index on activity email dedup keys after de-duplicating.
- Lint debt: 227 ESLint warnings (ratcheted), Python B904/F841, `utcnow()`.
- Pipeline forecast totals per currency (the forecast block is computed but
  not rendered); the Prospects page's duplicated inline call drawer.
- Prod data fixes that need the owner's go-ahead: users with a blank or
  `agency` role, deals without an account.
