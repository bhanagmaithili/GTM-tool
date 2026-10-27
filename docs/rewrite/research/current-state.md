# GTM-tool today: evidence for the rewrite plan

Measured on `origin/claude/crm-fixes` @ `c044107` (2026-10-26), the code prod and
staging run as `v0.261026-0987804-crmfixes2`. Counts come from `wc`, `grep`, and
a Python `ast` walk over `app/`. Behavioural problems are taken from the code
itself and from `docs/RELEASE_NOTES_CRM_FIXES_2026-10.md`. This note doesn't
reproduce the untracked 2026-10-23 review docs.

## 1. Snapshot

| Area | Measure |
|---|---|
| Backend size | 101.7k lines of Python in `app/`. By layer: `services/` 50.2k (121 files), `api/` 30.2k (48), `clients/` 6.3k (28), `tasks/` 5.5k (26), `models/` 4.2k (35), `repositories/` 3.0k (12), `core/` 1.3k (13) |
| HTTP surface | 388 route handlers in 45 endpoint modules (`app/api/v1/endpoints/`). `settings.py` alone has 51 |
| Data model | 43 SQLModel tables. 145 Alembic files, head `151`, written in 7 months (first: `001_initial_schema.py`, 2026-03-16) |
| Background work | Celery worker, priority worker and beat. 21 beat entries (`app/celery_app.py:95-228`) |
| Integrations | 27 client modules in `app/clients/`. 5 inbound webhooks: Instantly, Fireflies, tl;dv, Aircall, RB2B (`app/api/v1/endpoints/webhooks.py:709-1670`) |
| Frontend size | 101.6k lines of TS/TSX in 212 files. That includes `src/types/generated.ts` (25,879 lines), which no file imports. 31 routes in `src/App.tsx` |
| Tests | 142 backend test files (17k lines, 1,514 tests per the release notes) and 50 frontend test files (258 vitest tests) |
| History | 766 commits since 2026-03-18 from three main authors. Monthly peaks of 171 (April) and 174 (October) |

## 2. What is wrong, with evidence

### 2.1 Logic is concentrated in god files and god functions, with no enforced layering

- **Huge files.** 22 Python files exceed 1,000 lines:
  - `endpoints/analytics.py` (4,416), `services/tasks.py` (3,878), `endpoints/account_sourcing.py` (3,663), `services/account_sourcing.py` (2,928);
  - `services/icp_intelligence.py` (2,140), `services/zippy_tools.py` (2,070), `endpoints/webhooks.py` (1,685);
  - `services/personal_email_sync.py` (1,164).
- **Huge functions.** Of 2,473 functions, 119 exceed 100 lines and 40 exceed 200. The worst:
  - `_compute_sales_dashboard`, 2,069 lines (`endpoints/analytics.py:1907`);
  - `_apply_stage_playbook_tasks`, 1,769 lines (`services/tasks.py:688`);
  - `sales_activity_drilldown`, 888 lines (`endpoints/analytics.py:968`);
  - `_filtered_statements`, 841 lines (`repositories/contact.py:260`);
  - `instantly_webhook`, 549 lines (`endpoints/webhooks.py:710`).
- **Handlers do the persistence.** `app/api` contains 1,154 direct `select(` / `session.execute|add|delete|commit|get(` calls.
  - Of the 45 endpoint modules, 37 import `app.models`, 36 import `app.services` and 25 import `app.repositories`.
  - Dependencies also point upward: `app/tasks/enrichment.py` imports from `app.api`.
- **One rule, several write paths.**
  - Contacts are updated by `PUT /contacts/{id}` (`endpoints/contacts.py:692`) and again by `PUT /account-sourcing/contacts/{id}` (`endpoints/account_sourcing.py:3458`).
  - Deals have both `PUT` and `PATCH` (`endpoints/deals.py:749`, `:940`).
  - Side effects (history rows, stage alerts, SDR hand-off, meeting linking) have to be repeated on each path, and the October fix wave found several paths that skipped them.
- **Why this doesn't scale.** The biggest files are also the most-changed.
  - `frontend/src/pages/Contacts.tsx` was touched by 126 of the 766 commits.
  - `endpoints/analytics.py` and `endpoints/account_sourcing.py` were touched 86 and 84 times.
  - Every change lands in the same few thousand-line units, so review and testing can't stay local.

### 2.2 The data model is wide, denormalised and weakly constrained

- **Owner data is stored twice.** `Contact`, `Company` and `Deal` keep the owner both as an FK and as copied strings: `assigned_rep_email`, `assigned_rep_name`, `sdr_name`, `sdr_email` (`models/company.py:101-108`, `models/contact.py:53-56`).
  - `contacts.sdr_id` and `deals.sdr_id` have **no foreign key** (`models/contact.py:55`, `models/deal.py:172`).
- **Opportunity fields live on the account.** `Company` carries its own `opp_name`, `opp_amount`, `opp_arr` and `opp_multiyear_license_fee` (`models/company.py:182-189`), separate from `deals`.
- **`activities` is one wide table.** It mixes email columns (`email_message_id`, `email_to`/`cc`/`bcc` as comma-separated text) with call columns (`call_id`, `call_duration`, `recording_url`, `aircall_user_name`) and a JSONB `metadata` (`models/activity.py:19-48`).
  - Its only links are one `deal_id` and one `contact_id`, so a deal's timeline has to be inferred through `deal_contacts`.
  - That inference is how call metrics went missing from deal cards and reports.
- **Missing foreign keys.** `tasks` are polymorphic (`entity_type` + `entity_id`, `models/task.py:18-19`) and `signals.company_id` has no FK either.
- **Settings are one JSON row.** `WorkspaceSettings` is a single row (`id = 1`) holding about 15 JSON blobs (`models/settings.py:19-270`):
  - stage definitions (`deal_stage_settings`);
  - role permissions;
  - funnel configs;
  - **job state** (`sync_schedule_settings`);
  - OAuth tokens.
  - Writers read, modify and rewrite whole blobs. That is how a RecoTap sync erased a report "already sent" claim and caused duplicate report emails (release notes, "Reports: no more duplicate sends").
- **Free-text enums.** 162 status, stage, type and role columns are plain strings with no enum or check constraint. Configurable stages use generated keys such as `new_stage_18` and `new_stage_19`.
- **Naive timestamps.** Columns are `sa.DateTime()` without a time zone (`alembic/versions/001_initial_schema.py`), and the code has 383 `datetime.utcnow()` calls. Time-zone bugs recur in charts, reports and task due dates.
- **Few uniqueness guarantees.** The code has 13 `unique=True`, 7 `UniqueConstraint` and 6 `create_unique_constraint`. Dedupe is check-then-insert in application code.
  - The release notes still list unique indexes as pending follow-ups: email dedup key, `outreach_sequences` per contact, one open cadence task per enrollment.
- **Binary files are stored in Postgres.** `deal_documents.data` (`models/deal_document.py:35`) and Zippy's generated docs (`models/zippy.py:52`) are `LargeBinary` columns.
  - That's fine at this size, and it means Postgres is the only system of record.
  - Qdrant can be rebuilt from Drive.
  - Recorded-call audio is deleted after transcription (`models/call_recording.py:11-14`), and Aircall audio stays at Aircall.

### 2.3 Background work runs on polling schedulers and job state lives in JSON

- **Report polling.** Four report jobs poll every 15 minutes (`celery_app.py:152-175`). Each run decides "due and not yet sent" from the settings JSON, not from a per-occurrence record with a unique key.
  - The October fix added a send claim (`services/report_delivery.run_scheduled_send`) and a Redis single-run lock (`tasks/report_runner.py`, `core/locks.py`).
  - The claim still lives in the shared JSON blob, so the design is unchanged.
- **Syncs on fixed intervals.** Gmail syncs every 3 minutes, personal inboxes every 10, tl;dv every 5 and Instantly every 15 (`celery_app.py:132-179`).
  - Each job keeps its cursor and "last run" state its own way.
  - Overlap protection was added piecemeal (`app/core/locks.py`).
- **Long work ran inside API requests.** Drive knowledge indexing did (release notes: "now runs in the background"). So did the enrichment and ICP research flows, until they were routed to the priority queue (`celery_app.py:85-93`).
- **No transactional outbox.** Side effects run inline in the request, or are enqueued with no guarantee that they fire only if the transaction commits:
  - Instantly lead changes;
  - Google Chat posts;
  - web push (`tasks/push.py`);
  - notification emails.
- **Job health reported false success.** It recorded failures-as-values as success. That was partly fixed in October.
- **Celery is a poor fit for an async codebase.**
  - Celery workers are synchronous, so every async task drives its own event loop (`app/tasks/_runner.py:1-25`). That helper "had been copy-pasted into ten modules", four variants still differ, and tasks need a separate `task_session()` because asyncpg binds connections to the first loop that used them.
  - Beat is a singleton that has to be deployed with `strategy: Recreate`, or two schedulers run during a rollout (release notes, ops step 5).

### 2.4 Integrations are scattered and inconsistent

- **Webhook verification is optional.** `REQUIRE_WEBHOOK_SECRETS` defaults to false, and the release notes make enabling it an ops step.
  - The handlers are large and write domain tables directly; `instantly_webhook` alone is 549 lines.
  - Raw payloads are not stored, so a bad event can't be replayed or audited.
- **LLM model IDs are hard-coded in several modules.**
  - Anthropic Claude serves Zippy (`services/zippy_agent.py:25`), AI tasks (`services/ai_task_emitter.py:28`), briefs, and email and meeting classification (`claude-sonnet-4-6`, `claude-opus-4-6`, `claude-haiku-4-5-20251001`).
  - OpenAI provides embeddings (`clients/openai_embeddings.py`) and Whisper transcription (`tasks/transcribe_call.py`).
  - Moving them to config is a follow-up in the release notes.
  - Note for the plan: the "OpenAI powers Zippy" framing is out of date. Zippy runs on Anthropic today.
- **Credentials are scattered.** OAuth tokens live in `user_email_connections` and in three `*_token_data` blobs on `workspace_settings`. Encryption at rest exists (`core/encrypted_json.py`) but is opt-in (`TOKEN_ENCRYPTION_KEY`).

### 2.5 Frontend: page-sized components, no data layer, no design system

- **Page-sized components.** 18 files exceed 1,000 lines:

  | File | Lines | `useState` | `useEffect` | Inline `style={{` |
  |---|---|---|---|---|
  | `pages/Contacts.tsx` | 6,586 | 109 | 24 | 551 |
  | `pages/Settings.tsx` | 4,066 | 89 | 14 | 619 |
  | `pages/Pipeline.tsx` | 3,875 | 87 | 17 | 421 |
  | `components/deal/DealDetailDrawer.tsx` | 3,305 | 61 | 13 | 325 |

- **No design system.**
  - The code has 5,685 inline `style={{` blocks against 1,641 `className=`.
  - It has 6,125 hex colour literals with 1,081 distinct values, and per-file colour constants (`TEXT`, `MUTED`, `BORDER`, `ACCENT` each defined in four files).
  - Tailwind v4 is installed but barely used.
  - `components/ui/` holds only `Pagination.tsx` and `Skeleton.tsx`.
  - There are no shared dialog, drawer, table or form primitives, which is why accessibility (focus trap, `role="dialog"`, Escape) was missing everywhere.
- **No server-state layer.** The TSX has 309 `useEffect` calls, a hand-rolled TTL cache (`lib/cachedFetch.ts`), stale-response races, and errors shown as empty data.
- **Hand-written API client and types.**
  - The API client is written by hand: `lib/api/workspace.ts` is 1,472 lines, `lib/api/crm.ts` 981 and `lib/api/prospecting.ts` 854.
  - So are the types: `types/index.ts`, 927 lines.
  - Meanwhile `npm run types:gen` writes `types/generated.ts`, which nothing imports, so drift between the backend and the UI is invisible.
- **Duplicated helpers.** `fmtDate` exists in 4 files, `relativeTime` and `formatDuration` in 3, `formatDate`, `formatCurrency` and `formatRelative` in 2. The call drawer is duplicated inline in `Contacts.tsx` (release-notes follow-up).
- **The session token is in `localStorage`.** It lives under `beacon_token` and is sent as a Bearer token (`lib/api/core.ts:76`, `hooks/useBoardStream.ts:172`), so any XSS becomes a stolen session.
- **Lint debt is ratcheted, not fixed.** ESLint is held at 227 warnings (`.github/workflows/ci.yml`, frontend job).

### 2.6 Tests give little confidence where the risk is

- **Backend tests deliberately avoid the database.** See `tests/conftest.py:1-45`: "without standing up Postgres, Redis, Celery".
  - Mocks dominate: 422 `AsyncMock`, 43 `MagicMock` and 844 `monkeypatch` uses.
  - CI runs `pytest` with no Postgres or Redis service. Unique constraints, SQL semantics, migrations, locking and concurrency are therefore untested, and most of the October bugs were in exactly those areas.
- **The frontend's vitest suite is not run in CI.** The job runs lint, `tsc` and build only.
- **There are no end-to-end tests** of the key journeys: sign-in, pipeline move, call logging, sequences, reports.

### 2.7 Delivery and operations

- **Two charts with different resource names.** `helm/beacon-crm` deploys staging; `deploy/gtm-chart` deploys prod. Switching between them "is a migration, not an upgrade" (`deploy/README.md`).
  - Prod values files with secrets live outside git.
  - Prod ran builds that were never pushed. They were recovered on 2026-10-26 (release notes, "Production code captured").
- **Unmaintained database images.** Prod Postgres and Redis are Bitnami subcharts pinned to `bitnamilegacy/postgresql` and `bitnamilegacy/redis` (`deploy/gtm-chart/values.yaml:8,49`). Bitnami moved its free images to that legacy repository in Aug–Sep 2025, and it **receives no further updates** (see [GitLab's chart issue](https://gitlab.com/gitlab-org/charts/gitlab/-/issues/6089) and [Northflank's summary](https://northflank.com/blog/bitnami-deprecates-free-images-migration-steps-and-alternatives)).
- **Backups are manual.** They're a PowerShell `pg_dump` run by hand (`docs/PROD_BACKUPS.md`). There's no PITR and no scheduled restore test.
- **Mutable image tags on staging.** The staging chart's images default to `tag: latest` (`helm/beacon-crm/values.yaml`).
- **Routing lives outside both charts.** Both Services are `ClusterIP`, so routing `gtm.beacon.li` to the frontend and API is configured outside both charts. This matters for any path-based migration.

### 2.8 Dormant code inflates the surface

- **System-generated tasks are off in production.** `ENABLE_SYSTEM_TASKS` defaults to `False` (`app/config.py:120-127`), and `tasks/cadence_scheduler.py:27` says "With ENABLE_SYSTEM_TASKS off (production today)".
  - That switch short-circuits every automated task generator: the AI task emitter (`services/ai_task_emitter.py`, 1,266 lines), deterministic critical rules, the stage playbook (`_apply_stage_playbook_tasks`, 1,769 lines), hygiene tasks and email-derived tasks.
  - So most of `services/tasks.py` (3,878 lines) is dormant in prod. A rewrite should port it only if the owner wants auto-tasks back.
- **Hard-coded UI flags hide finished features:**
  - `SHOW_MEDDPICC_AUTO_FILL = false` (`components/deal/MeddpiccPanel.tsx:13`);
  - `SHOW_WEBSITE_RESEARCH` and `SHOW_DATA_FRESHNESS = false` (`pages/AccountSourcingCompanyDetail.tsx:810-813`).
- **Where this leaves the audit.** These are the first candidates for the phase-0 usage audit's keep/drop list.

## 3. Integration inventory (what the migration must carry)

| Integration | Code today | Schedule / entry point | State that must survive |
|---|---|---|---|
| Google sign-in (+ beaconli.com/.co aliases) | `endpoints/auth.py`, `models/user_alias.py` | OAuth callback | users, aliases, the same OAuth client |
| Gmail shared inbox | `clients/gmail_inbox.py`, `tasks/email_sync.py` | beat every 3 min | `workspace_settings.gmail_token_data`, cursor, `activities.email_message_id` |
| Gmail personal sync | `services/personal_email_sync.py`, `tasks/personal_email_sync.py`, `endpoints/personal_email_sync.py` | beat every 10 min (fan-out per user) | `user_email_connections` tokens and cursors |
| Report and notification email | `clients/gmail_sender.py` (`services/report_delivery.py`, `account_assignment_notify.py`), `clients/resend_client.py` (`services/meeting_automation.py`, `endpoints/intelligence.py`) | — | `report_sender_token_data`, recipients |
| Google Calendar | `clients/google_calendar.py`, `services/calendar_sync.py` | piggybacks on the personal inbox sync (`tasks/personal_email_sync.py:215`) | tokens (shared with Gmail), event IDs on `meetings.external_source_id` |
| Google Drive knowledge | `clients/google_drive.py`, `clients/qdrant.py`, `endpoints/drive.py`, `endpoints/knowledge.py`, `tasks/knowledge_indexing.py` | on demand (background job) | `indexed_drive_files`; the vectors can be rebuilt |
| Google Chat | `tasks/ae_meeting_reminder.py` (incoming-webhook URL; non-prod spaces allowlisted at `:256-269`) | daily 12:30 UTC | space webhook URL |
| Instantly | `clients/instantly.py`, `tasks/instantly_sync.py`, `webhooks.py:709` | webhook + beat every 15 min | campaign and lead IDs on contacts/companies, `outreach_sequences`, webhook registration |
| Aircall | `clients/aircall.py`, `endpoints/aircall.py`, `webhooks.py:1320`, `aircall-everywhere` widget (`App.tsx:98`) | webhook | `activities.call_id`, recording URLs (audio stays at Aircall) |
| In-app call recording | `endpoints/call_recordings.py`, `tasks/transcribe_call.py` (OpenAI Whisper) | priority queue; reaper every 30 min | `call_recordings` rows (audio deleted after transcription) |
| tl;dv | `clients/tldv.py`, `services/tldv_sync.py`, `webhooks.py:1296` | webhook + beat every 5 min | meeting IDs, transcripts in `meetings`/`activities` |
| Fireflies | inline in `webhooks.py:1263` | webhook | transcripts |
| RB2B | inline in `webhooks.py:1670` | webhook | visit signals |
| RecoTap | `clients/recotap.py`, `services/recotap*.py`, `tasks/recotap.py` | daily 04:00 UTC + weekly | `recotap_accounts`, `recotap_deal_pushes` |
| ClickUp import | `services/clickup_import.py`, `endpoints/crm_imports.py`, `tasks/crm_import.py` | admin action | `deals.external_source(_id)` |
| Enrichment (Apollo, Hunter, BuiltWith, news, web search, Playwright) | `clients/apollo.py`, `hunter.py`, `builtwith.py`, `news.py`, `web_search.py`, `playwright_scraper.py` | priority queue | `companies.enrichment_*`, `signals` |
| Anthropic Claude | `clients/anthropic_client.py`, `clients/claude.py` (Zippy, AI tasks, briefs, classification) | inline and jobs | `zippy_*` tables, AI fields on deals, meetings, activities |
| OpenAI | `clients/openai_embeddings.py`, `tasks/transcribe_call.py`, `services/text_extraction.py` | jobs | none (derived) |
| Web push | `endpoints/push.py`, `tasks/push.py` | queued | `push_subscriptions`, VAPID keys |
| Scheduled reports | `tasks/sales_reports.py` (US and India pods), `tasks/weekly_digest.py`, `tasks/team_activity_report.py`, `services/report_delivery.py` | beat every 15 min (self-gating) | schedules, recipients and send claims in `workspace_settings.sync_schedule_settings` |

## 4. What is worth keeping

- **Domain knowledge.** Stage playbooks, disposition effects, ICP scoring, pod report definitions, the sequence and cadence rules, and the RecoTap/Instantly mappings. Port the rules, not the code shape.
- **The 1,514 backend tests,** read as a behaviour specification for porting, even though they're mock-based.
- **October fixes that become target-architecture defaults:**
  - one-time-code sign-in;
  - provider-native webhook verification;
  - per-lead Instantly removal;
  - Zippy's confirm-before-write cards;
  - encrypted token storage;
  - Redis single-run locks;
  - the non-prod outbound allowlists;
  - "danger zone" admin actions.
- **UUID primary keys on every core table.** Rows keep their identity across the migration, and URLs and external references stay valid.
- **The realtime board stream over Redis pub/sub** (`services/realtime.py`). It's a reasonable pattern to keep behind a cleaner event API.
