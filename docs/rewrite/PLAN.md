# GTM-tool rewrite plan

> **Status:** proposal for the owner's approval. No rewrite code gets written until it's approved.
> **Branch:** `claude/rewrite-plan`, cut from `origin/claude/crm-fixes` @ `c044107`, which is what prod runs.
> **Parity contract:** [FEATURES.md](FEATURES.md), every existing feature with a target module and phase.
> **Research notes:** [`research/`](research/).
> - [current state](research/current-state.md);
> - [backend routes, jobs and tasks](research/api-and-jobs-inventory.md);
> - [UI features: prospecting and accounts](research/features-prospecting-accounts.md);
> - [UI features: pipeline, meetings and admin](research/features-pipeline-meetings-admin.md);
> - [Bao](research/studio-bao.md);
> - [Cullinan](research/studio-cullinan.md);
> - [Twenty / Atomic / Frappe](research/oss-crms-twenty-atomic-frappe.md);
> - [EspoCRM / Krayin / Odoo](research/oss-crms-espo-krayin-odoo.md).

## 0. Summary

**Recommendation: rebuild the CRM from scratch, module by module, on the existing Postgres database and inside the existing deployables (a "strangler" rewrite), not as a big-bang rewrite.**

**Owner's requirements.**
- **Every existing feature carries over.** It may work differently, but it must be there.
- **The UI is a real redesign**, not a port. It's built on Studio's design language and the strongest patterns from open-source CRMs.

The parity contract is [FEATURES.md](FEATURES.md):
- every feature found in today's code, with an ID and its target module and phase;
- every backend route, job and webhook ([research/api-and-jobs-inventory.md](research/api-and-jobs-inventory.md)).

A module is finished only when every item it owns has been checked off in the new UI.

**How it works.**
- New code goes into new packages under new rules:
  - backend: `gtm/`, a modular monolith;
  - frontend: `src/app`, `src/features` and `src/shared`.
- Each module's legacy code is deleted once its replacement has been live and stable for 1–2 weeks, and every FEATURES.md item it owns has been ticked.
- The database, the migration chain, the URLs and webhook endpoints, the Docker images and the AKS/Helm/ACR pipeline all stay single throughout.

**Why not big-bang.** The risk in this rewrite isn't moving the data. Prod is small: about 770 deals, 1.6k accounts, 7k prospects, 61k activities, 7.5k call recordings, 1.85k meetings, 3.8k tasks and 23 users, which a dump/restore moves in minutes. The risk is matching the behaviour of what the team uses every day:
- 388 HTTP routes;
- 21 scheduled jobs;
- 5 inbound webhooks;
- a dozen external systems.

The strangler makes every step reversible with a flag flip until its final "contract" step. Integrations move one at a time on unchanged URLs, and users get value from about week 9 instead of at the end.

**What changes is the architecture, not the language.**
- Python/FastAPI and React/TypeScript stay. That's what the team knows, and it lets old and new code run in one process. Studio's own stack (Node/Koa, MongoDB, a JavaScript Next.js app) is a source of patterns, not a template (§2).
- What's new:
  - typed SQLAlchemy 2 models and separate Pydantic contracts in place of SQLModel;
  - one write path per business action;
  - a generated TypeScript client;
  - a real design system;
  - server state managed by TanStack Query;
  - Postgres-backed job and event plumbing (outbox, webhook inbox, per-occurrence job runs);
  - tests that run against a real Postgres.

**Data.**
- Physical table names and every UUID stay the same.
- The target schema is reached per module by expand → backfill → switch reads → contract.
- Each step is rehearsed on a restored prod snapshot and reconciled against counts and checksums, with a verified backup taken before it.

**Prospecting and enrichment** (owner request, 2026-10-27).
- Finding companies and people, enriching them and getting leads is in scope as a first-class capability, not just ported (§6.4).
- Company prospecting ships with Accounts and people prospecting with Prospects.

**UI and features.**
- The UI is redesigned around what each role does every day: My day, call mode, one record page with the timeline at its centre, saved views, ⌘K, and AI in context (§4.9).
- §6 lists the improvements to existing features (borrowed from Studio and the open-source CRMs) and optional new features, starting with marketing's lead intake.

**Effort.** Roughly 77–97 engineer-weeks for full parity, the redesign and prospecting: about 9–11 months with two engineers, or 6–8 with three. The optional new features add 17–22 ew. The first new screens reach users at milestone M1, around week 9.

**Decisions needed now** (full list in §10):
1. Approve the strangler approach.
2. Staffing, and a no-new-features-in-legacy rule.
3. Move Postgres off the unmaintained `bitnamilegacy` image (managed Azure PostgreSQL recommended).
4. Allow a locked-down rehearsal environment restored from prod data.
5. A part-time designer for phases 1–2, and which new features (§6.3) to schedule.

---

## 1. Current state: what's wrong and why it doesn't scale

Full evidence with paths and counts: [research/current-state.md](research/current-state.md). In short:

| Problem | Evidence | Why it blocks scale |
|---|---|---|
| Logic sits in god files and god functions | 22 Python files over 1k lines. `_compute_sales_dashboard` is 2,069 lines (`endpoints/analytics.py:1907`) and `_apply_stage_playbook_tasks` 1,769 lines (`services/tasks.py:688`). 40 functions exceed 200 lines | Every change lands in the same few units. The hottest files are also the biggest (`Contacts.tsx` was touched by 126 of 766 commits) |
| No enforced layers; several write paths | 1,154 direct ORM calls in `app/api`. Contacts are updated via `contacts.py:692` **and** `account_sourcing.py:3458`. Deals have both PUT and PATCH (`deals.py:749`, `:940`) | Rules such as history rows, SDR hand-off, stage alerts and DNC stops must be re-implemented per path. The October fixes found several paths that skipped them |
| Weakly constrained, denormalised data model | Owner names copied next to FKs. `sdr_id` without an FK. Polymorphic `tasks.entity_id`. One wide `activities` table. 162 free-text status columns. Naive timestamps. Few unique constraints | Duplicates and drift are prevented only by application code, and timezone bugs recur |
| Configuration **and job state** in one JSON row | `workspace_settings` (`models/settings.py:19-270`) holds stages, permissions, OAuth tokens and report "already sent" claims | Writers race on whole blobs. This was the mechanism behind the duplicate report emails |
| Polling schedulers, no outbox, no webhook inbox | 21 beat entries. Reports poll every 15 min. Webhook handlers write domain tables inline (`instantly_webhook` is 549 lines) | Double sends, lost or duplicated events, and nothing to replay after a bug |
| Frontend without a data layer or design system | `Contacts.tsx` is 6,586 lines with 109 `useState` calls. The UI has 5,685 inline style blocks and 1,081 distinct hex colours. `components/ui/` has 2 files. API client and types are hand-written, while the generated types are unused | Each page re-invents fetching, caching, dialogs, tables and formatting, so the same bugs recur page by page |
| Tests miss the risky parts | Backend tests deliberately avoid Postgres (`tests/conftest.py`). CI has no DB, does not run vitest, and has no e2e tests | Constraints, migrations, concurrency and SQL semantics, where most of October's bugs were, go untested |
| Fragile delivery and ops | Two different charts for staging and prod. Builds once reached prod off GitHub. Prod Postgres/Redis run on `bitnamilegacy` images, which no longer get updates. Backups are a manual PowerShell `pg_dump` | Data safety depends on people remembering steps |

What to keep:
- the domain rules, read as a specification;
- the October fixes, which become defaults in the new design: one-time-code sign-in, webhook verification, per-lead Instantly removal, Zippy confirm cards, encrypted tokens, run locks, non-prod outbound allowlists;
- UUID keys;
- the realtime board stream pattern.

---

## 2. Lessons from Bao and Cullinan

Full notes, with paths: [research/studio-bao.md](research/studio-bao.md) and [research/studio-cullinan.md](research/studio-cullinan.md). Both were read-only at branch `llmGuard`. Paths below are relative to each repo.

**Neither is a stack template.**
- **Bao** is Node 22 + Koa on MongoDB/Mongoose, with RabbitMQ, custom scheduler and workflow engines, and no relational DB or migration framework.
- **Cullinan's Studio** is a JavaScript-only Next.js 16 app. It's a backend-for-frontend with 458 hand-written route handlers in front of five backends.

What transfers is **patterns**. Both repos also share the CRM's weak spots:
- no effective CI gates;
- tests that mock the database;
- hand-written API contracts;
- lint rules left at `warn`;
- agent guides (`CLAUDE.md`) that drift from the code.

The rewrite has to beat them on exactly those points.

### Adopt (mostly as-is)

| Pattern | Where | In the CRM |
|---|---|---|
| Thin router → controller → service; services get an explicit context (`{user, request_id}`), never the HTTP object | bao `apps/matrix/src/components/graphNode/controller.js:5-12` | `modules/*/api.py` → `service.py(ctx, …)` (§4.2) |
| Optimistic concurrency: version on the record, 409 on conflict, **one** global conflict dialog | bao `apps/spyder/src/middleware/errorHandler.js:10-16`; cullinan `apps/studio/lib/fetcher.js:59-68`, `CLAUDE.md:200-227` | `version` on deals/contacts/accounts; a fetch middleware opens the dialog |
| Partial unique indexes as the idempotency backstop ("closes the race a check-then-insert can't") | bao `apps/spyder/src/models/schema/credentialVault.js:52-58`, `meetInfo.js:105-108` | Ledger row D2 |
| Webhook ledger: verify → store raw under a unique dedup key (30-day TTL) → process. Named, pure, fail-closed verifiers in one registry | bao `apps/blackbox/src/components/events/consumer.js:71-265`, `events/verifiers/index.js` | `inbound_events` + `integrations/*/verify.py` (§4.4) |
| OAuth refresh: 60 s expiry skew, per-connection refresh lock, proactive refresh job, health states `ok`/`degraded`/`needs_reauth`. Plaintext bookkeeping beside the encrypted blob | bao `apps/blackbox/src/components/apps/auth/oauth2Strategy.js:374-428`, `jobs/refreshOAuthTokens.js`, `models/schema/connectors.js:4-20` | `integration_connections` + a "Reconnect Google" banner |
| SSRF guard on server-side URL fetches (private, link-local and CGNAT blocked; fails closed on DNS errors) | bao `apps/blackbox/src/components/apps/runtimes/ssrf.js` | Already started in `app/core/url_safety.py`; made the only way enrichment fetches URLs |
| Bulk work as task and item rows: attempts, heartbeat, stale-lease reclaim, partial-failure rules | bao `apps/matrix/src/components/bulkTask/handlers/BaseHandler.js:52-54,376-437` | `job_runs` + `job_items` for imports, enrichment, Drive indexing |
| One audit row per scheduled firing with a stable dispatch id | bao `apps/copilot/src/models/schema/schedulerAuditLog.js:4-12` | `report_runs` UNIQUE(schedule, period) |
| Per-entity change history with actor | bao `apps/spyder/src/models/plugins/versionPlugin.js:55-93` | `audit_log`, written in the same transaction by trigger. Bao's runs after the save, outside the transaction |
| Server-side session row behind the token, revocable; httpOnly cookie, so the browser never holds the token | bao `apps/spyder/src/repository/auth/index.js:30-50`; cullinan `apps/studio/lib/server/heimdall.js:215-223` | §4.8. FastAPI sets the cookie itself (`SameSite=Lax`), with no BFF. Last-seen writes are throttled |
| JSON logs with trace IDs, OTel first-import, RED metrics labelled by route template, job last-success gauges, `/healthz` before auth | bao `packages/lib/src/logger.js`, `tracing/register.js`, `metrics/index.js` | §4.12 |
| One chart, one Deployment helper (probes, `checksum/secret`, preStop, securityContext, PDB). Values encrypted with sops in git. A Makefile with **required** env/context vars and `diff` before `upgrade` | bao `infra/beacon/templates/_helpers.tpl:689-940`, `.sops.yaml`, `infra/Makefile:1-89` | §4.13 |
| Hook factories with one return shape. Global fetch defaults (no refetch on focus, retry only 5xx with backoff). URL holds filters and the open drawer. A job poller that stops at a terminal state | cullinan `apps/studio/lib/factories/createListHook.js:35-85`, `lib/swr-config.js:15-75`, `hooks/useQueryParam.js:25-55`, `hooks/useJobPoller.js:26-29` | TanStack Query `queryOptions` factories per entity; URL search params; job progress polling |
| A small in-app UI kit on Radix, imported through one barrel. `cn()` (clsx + tailwind-merge). CSS-variable tokens. Table with built-in skeleton, empty and error states | cullinan `apps/studio/components/ui/index.js`, `lib/utils.js:8-10`, `app/globals.css:9-31`, `components/ui/Table.jsx:34-96` | `shared/ui` in TypeScript. Tokens mapped into the Tailwind theme (not `bg-[var(--x)]`, of which Studio has 11k) |
| ESLint rule banning hex colours | cullinan `apps/studio/eslint.config.js:26-78` | As **error**, plus a ban on the `style` prop. Studio left both at `warn` and still has 765 inline styles |
| Fail-safe permission hooks: a missing capability hides the control and never shows it. Nav items declare their capability | cullinan `apps/studio/hooks/usePermissions.js:65-71,124-221` | One `/me` payload with capabilities |
| Central fetcher: errors carry status and message; every request gets a W3C `traceparent` | cullinan `apps/studio/lib/fetcher.js:43-133`, `lib/trace.js:20-22` | Middleware in the generated client |
| One canonical reference feature that new features copy | cullinan `apps/studio/CLAUDE.md:112-118`, `instructions.md:326-338` | Accounts is built first as the reference module, backend and frontend |

### Avoid

- **Layering by convention only.** Bao has a single models barrel, no import rules and 1.9k-line services (`apps/spyder/src/models/index.js`). Cullinan has no boundary lint.
  - Use import-linter and ESLint boundaries as CI errors instead.
- **Opt-in auth and permission checks per route.** In Bao, 214 permission decorators cover 478 handlers, so coverage depends on every route remembering it.
  - The CRM instead requires auth on every router, with an explicit public list: login, webhooks, health.
- **Hand-written contracts.** Bao's Matrix has a 6,676-line OpenAPI file written by hand, and Cullinan's 26-module client is also hand-written.
  - Generate both from FastAPI and fail CI on drift.
- **DB-mocked "integration" tests.** One concrete result: Blackbox saves `health: 'healthy'` against a schema enum of `ok`/`degraded`/`needs_reauth`/`error`, and only a real database would catch it (`apps/blackbox/src/components/apps/base.js:447`).
- **Webhook authentication that relies on a secret URL, or skips verification when signature headers are missing.** The CRM verifies every webhook with the provider's own mechanism and fails closed.
- **Unauthenticated encryption without key IDs.** Keep Fernet/MultiFernet with key rotation, as the CRM already does.
- **Machinery a 23-user CRM doesn't need:**
  - multi-tenancy (`orgId` in every query);
  - branches and sandboxes;
  - the 800-file YAML connector catalogue;
  - Kubernetes Jobs spawned from API pods;
  - custom lease, fence and reaper workflow engines;
  - the Next.js BFF layer;
  - seven apps in a Turborepo;
  - four rich-text editors.
- **Session replay that sends user emails to a third party** (Clarity, `apps/studio/providers/ClarityTracker.jsx:13-27`), and any session shortcut that exposes the token to JavaScript or allows credentialed cross-origin calls.

**Consequences for the plan**
- §4 and §5 take the CRM's stack (Python + Postgres + React/TS), not Studio's.
- Studio's design system lives inside `apps/studio` as JavaScript, not as a consumable package. The CRM re-implements a small kit in TypeScript that reuses Studio's design language (tokens, type, primitives, icons), as the owner asked (§4.9).
- The security weaknesses found in Bao and Cullinan were written up privately for the Studio owners. They're not committed here and aren't CRM work.

---

## 3. What other CRMs do

Full notes, with source links and the versions read on 2026-10-26: [Twenty / Atomic / Frappe](research/oss-crms-twenty-atomic-frappe.md) and [EspoCRM / Krayin / Odoo / Erxes](research/oss-crms-espo-krayin-odoo.md).

| | Twenty | Atomic CRM | Frappe CRM | EspoCRM | Krayin | Odoo CE | Erxes |
|---|---|---|---|---|---|---|---|
| Stack | TypeScript: NestJS, TypeORM, GraphQL, BullMQ, Postgres; React 19 | React 19 + Vite on Supabase | Python on Frappe, MariaDB; Vue 3 | PHP 8, own ORM; custom JS SPA | Laravel 12, MySQL; Blade + Vue | Python, Postgres; OWL | Node/TS, MongoDB, GraphQL federation |
| License | AGPL + commercial Enterprise files | MIT | AGPL | AGPL; key add-ons paid | MIT | LGPL; Enterprise apps absent | AGPL + SaaS clause + EE |
| Custom fields | Metadata + runtime DDL, schema per workspace | Edit SQL and code | DocType metadata + `ALTER TABLE` | JSON metadata → real columns | EAV | `x_` runtime DDL, or JSONB "Properties" | Embedded properties |
| Timeline / audit | Domain events projected into timeline rows; audit log paid | "Created" rows only | Version diffs + status log | Stream notes; audited fields as JSON | Activities with JSON old/new | Chatter + typed tracked-field changes | Logs module |
| Automation | Visual workflows (record, cron, webhook triggers) | None | Automation Flow (beta) with good safeguards | Hooks and formula; workflows paid | Tiny event + conditions + actions table, inline | `base_automation`: rich triggers incl. time-based | Automation graph |
| Email sync | Gmail API history cursor, Message-ID dedupe, participant matching | BCC/forward capture | IMAP | IMAP; Gmail OAuth paid | One IMAP mailbox | IMAP/XOAUTH2, advisory-lock dedupe | Email worker |
| Search | `tsvector` + ILIKE fallback | Generated `tsvector` + GIN | LIKE | LIKE + optional FTS | LIKE | ILIKE + trigram | — |
| Adopt instead of rewriting? | Conditional, unlikely | No | No | No (hybrid possible) | No | No (best reference for mechanics) | No |

### Adopt or rewrite? Rewrite.

**The integration work doesn't depend on the platform.** Every candidate still leaves Beacon to build most of its integrations itself:
- Instantly, Aircall, tl;dv/Fireflies, RB2B, RecoTap, ClickUp;
- Drive knowledge, Zippy and the briefs;
- Chat and the scheduled reports.

(See the carry-over matrices in both notes.)

**With full feature parity required, Beacon's own modules would have to be rebuilt as extensions too:**
- account sourcing and ICP enrichment;
- cadences;
- pod call reports and analytics;
- Zippy's tools;
- call recording with consent;
- marketing inbound;
- the data room.

The notes' adoption estimates cover integrations and migration only, not those modules:

| Platform | Estimated effort |
|---|---|
| Twenty | 4–7 person-months, plus ~0.2 FTE a year of upgrade work |
| Frappe | 5–8 person-months |
| EspoCRM | 6–9 engineer-months |
| Odoo | 6–10 engineer-months, plus a framework tax |
| Krayin | 10+ engineer-months |

**Twenty is the only credible candidate, and its costs are high:**
- it moves the team to TypeScript/NestJS;
- sandboxed extensions need AWS Lambda, while Beacon runs on Azure;
- it ships breaking releases about weekly;
- audit logs, SSO and row-level permissions are commercial.

If leadership wants evidence first, a time-boxed 1–2 week Twenty spike would settle it (open question 1): import 1k records, sync two mailboxes, and port one webhook as a Python sidecar.

### Borrow, and where it lands

| # | Pattern | From | In this plan |
|---|---|---|---|
| 1 | One row per connected mailbox or calendar with a sync stage, the provider cursor (Gmail history ID) and watchdogs for stuck or failed channels. Push notifications only speed it up | Twenty | `integration_connections` + `sync_cursors` (§4.4, §4.5) |
| 2 | One canonical email per RFC Message-ID with per-mailbox associations, so the shared inbox and a rep's own copy become one message<br>• Participants are matched to prospects on all their emails and re-matched when an email changes.<br>• Link order: References → reply → from/reply-to/to → contact → account | Twenty, EspoCRM, Odoo | `email_messages` (§4.3), email module |
| 3 | The timeline as a projection of domain events, routed to every related account, prospect and deal. Typed field-change rows for audited fields | Twenty, Odoo tracking | `activities` + `activity_links` + `audit_log` (§4.3) |
| 4 | Deterministic upsert keys for vendor data, plus a scheduled backfill and "healer" job and a dead-letter log | Twenty's Fireflies app, Frappe | Integration template (§4.5) |
| 5 | Calendar sync tokens per calendar, with a full resync when a token expires. Cancellations and declines update the meeting | Odoo, Twenty | Meetings module |
| 6 | Automation rules sized for a small team<br>• Stored as data: event + conditions + actions.<br>• Triggers support pre/post filters for transitions, and time-based triggers.<br>• Safeguards: kill switch, recursion limit, auto-disable after repeated failures, dry run, run log | Krayin, Odoo, Frappe | New feature N2 (§6.3) |
| 7 | An outbound webhook contract: per-event subscriptions (including field updates), HMAC signature, retries, unsubscribe on 410, DNS-pinned SSRF guard. Scoped API keys tied to a role | EspoCRM, Krayin | New feature N3 (§6.3), §4.8 |
| 8 | Imports with a column mapping, then test, then import<br>• Update-by keys and per-entity duplicate fields.<br>• Batches with an error budget.<br>• "Revert this import" | Odoo, EspoCRM, Krayin | Imports module (§6.2) |
| 9 | Postgres search: generated `tsvector`, partial GIN indexes, prefix match, per-type caps, ILIKE fallback with a timeout | Atomic, Twenty | §4.7 |
| 10 | Pipeline health: time-in-stage, "rotten" days, several pipelines with stage → status mapping | Odoo, Krayin, EspoCRM | Deals module (§6.2) |
| 11 | Enrichment as data: per-value provenance and a write policy per field | Frappe | Accounts (§6.2) |
| 12 | Phone numbers normalised with `phonenumbers`, plus a digits-only search column | Frappe | Calls: Aircall matching |
| 13 | Capability flags as a mechanism, limited to today's workspace-level powers (`crm_import`, `manage_team`, `manage_reports`, …). Record actions stay open by owner decision, so no new checks are added for them | EspoCRM | `role_capabilities` (§4.8) |
| 14 | Forward-to-log: forwarding an email (including received mail) logs the parsed original against the right records | Atomic's inbound-email handler | N8, which extends today's CC-to-Zippy capture |
| UI | Generic views over records (table, board, calendar), a command menu, record pages with fields + timeline, a chatter-style composer, and spreadsheet-style import | Twenty, Odoo, Frappe | §4.9 |

### Avoid

- **Runtime schema engines and user-triggered DDL** (Twenty's metadata runner, Frappe DocTypes, Odoo `x_` fields, EspoCRM rebuild). They're large machinery for one workspace.
- **EAV** (Krayin): slow filters and no per-field indexes.
- **Arrays or "Dynamic Links" as relations** (Atomic, Frappe). Twenty's per-type nullable-FK junction, which is what `activity_links` uses, is the right model.
- **JSON-only audit** (EspoCRM, Krayin): you can't report on it.
- **Automation that runs inline or inside the triggering transaction with failures only logged, and fire-and-forget webhooks** (Krayin, Odoo).
- **Mailbox cursors kept in user-visible flags, or blind time-window rescans** (Odoo UNSEEN, Krayin).
- **Business logic in the browser** (Atomic's CSV import and merge, Frappe's eval'd form scripts).
- **Record-level ACL machinery.** It's out of scope by owner decision.
- **Framework gravity and paywalled essentials.**

---

## 4. Target architecture

### 4.1 Principles

0. **Feature parity is the contract.** Nothing in [FEATURES.md](FEATURES.md) is dropped. Behaviour may change when the new design is better, but every change is written down next to the item and approved on the pilot.
1. **One write path per business action.** For example, `deals.change_stage(...)` is the only code that changes a stage. The API, Zippy tools, webhooks, imports and jobs all call it. Side effects are emitted as events in the same transaction.
2. **The database guards the invariants:**
   - foreign keys everywhere;
   - unique keys for every external ID and dedupe rule;
   - check constraints or lookup tables for statuses;
   - `timestamptz` everywhere.
3. **Postgres is the system of record for work too.** Outbox events, received webhooks, job runs and sync cursors are rows with unique keys, not values in a JSON blob.
4. **Contracts are generated, never hand-copied.** OpenAPI from the backend produces the TypeScript client and query hooks, and CI fails on drift.
5. **Small units, enforced by tooling:**
   - module boundaries checked in CI;
   - file and function size limits;
   - no inline styles or raw colours in new UI code.
6. **Open in-team access is a product rule, not an accident.** It's implemented explicitly in one access-policy module and pinned by tests, so nobody "fixes" it by accident (§4.8).
7. **Nothing leaves the building from non-prod.** One outbound gate for email, Chat, Instantly, Aircall and push.
8. **Configurable without engineering, assistive by default** (owner request, 2026-10-27). Reps and sales ops shape the CRM themselves, so engineering isn't the bottleneck, but nobody has to set anything up to start:
   - **Zero-config defaults** that match how the team works today, so a new rep is productive on day one.
   - **Personal settings** each person keeps for themselves: table columns and order, saved views. Stored server-side per user (`user_preferences`), so they follow the rep to any device.
   - **Team vocabularies** admins (later, permitted roles) edit in Settings: statuses, personas, dispositions and other picklists, with labels, colours, order and **behaviour flags** (`requires_reason`, `parks`, `updates_account`, …). Code asks for behaviour through a flag, never a hard-coded value (`gtm/platform/picklists.py`).
   - **Assistance, not chores:** enrichment, persona, time zone and owner inheritance fill fields so reps don't type them.
   - **Automation rules** (N2, §6.3) that reps and sales ops build themselves. Every module emits the events those rules need from its first release, so rules can be added later without touching module code.

### 4.2 Backend: a modular monolith

```
backend/src/gtm/
  platform/        config, db, auth, audit, jobs, outbox, inbox, outbound_gate, ai, http, errors,
                   pagination, flags, realtime — no business rules, imports no module
  modules/
    accounts/      api.py  schemas.py  service.py  repo.py  models.py  events.py  jobs.py  tests/
    prospects/  deals/  timeline/  tasks/  sequences/  calls/  email/  meetings/
    intelligence/  assistant/  knowledge/  reports/  analytics/  marketing/  imports/  admin/
  integrations/
    google/ (auth, gmail, calendar, drive, chat)  instantly/  aircall/  tldv/  fireflies/
    rb2b/  recotap/  clickup/  webpush/  anthropic/  openai/
  migrations/      Alembic (one chain; see §7.3)
```

- **Module anatomy.**
  - `api.py` holds thin FastAPI routers.
  - `schemas.py` holds the Pydantic request and response models: the public contract.
  - `service.py` holds the commands and queries; it owns transactions and emits events.
  - `repo.py` holds the SQLAlchemy queries for the module's own tables only.
  - `models.py` holds the typed ORM models.
  - `events.py` declares the module's domain events, and `jobs.py` its background work.
- **Boundaries.** A module calls another module only through its `service` functions or by handling its events. `integrations/*` translate external payloads into module commands and never touch tables directly. `platform` imports no module. All of this is enforced with `import-linter` contracts in CI.
- **Size budget.** Files stay under ~400 lines and functions under ~60, enforced with ruff complexity and statement-count rules. Exceptions are reviewed explicitly.
- **Concurrency.** Records edited in drawers (deals, prospects, accounts) carry a `version` column, and PATCH uses JSON Merge Patch with a version check, returning 409 on conflict. MEDDPICC is stored as one row per dimension, so two people editing different dimensions can't overwrite each other.
- **API conventions.**
  - New endpoints live under `/api/v2`.
  - Errors are RFC 9457 problem+json.
  - Lists use cursor pagination with typed filters.
  - Saved views are stored on the server, replacing `localStorage` filters.
  - Webhook URLs stay exactly where they are today (§7.5).

### 4.3 Data model

Core entities. Physical table names stay; the code uses the domain names Account, Prospect and Deal.

```mermaid
erDiagram
  users ||--o{ accounts : owns
  accounts ||--o{ account_domains : has
  accounts ||--o{ contacts : employs
  accounts ||--o{ deals : has
  pipeline_stages ||--o{ deals : classifies
  deals ||--o{ deal_contacts : involves
  contacts ||--o{ deal_contacts : "is on"
  deals ||--o{ deal_qualification_items : "MEDDPICC rows"
  activities ||--o{ activity_links : "links to account/contact/deal"
  activities ||--o| email_messages : "detail (email)"
  activities ||--o| calls : "detail (call)"
  meetings ||--o{ meeting_attendees : has
  meetings ||--o{ meeting_notes : "tl;dv / Fireflies"
  sequences ||--o{ sequence_steps : has
  sequences ||--o{ enrollments : runs
  contacts ||--o{ enrollments : "is in"
  contacts ||--o{ campaign_memberships : "Instantly leads"
  tasks }o--o| accounts : "about (FK)"
  tasks }o--o| contacts : "about (FK)"
  tasks }o--o| deals : "about (FK)"
  enrollments ||--o{ tasks : "cadence steps"
```

#### Main changes from today

**Accounts**
- `companies.domain` and `additional_domains` become `account_domains`: one row per normalised domain, unique among live accounts. Merges and imports dedupe on it.

**Ownership**
- `owner_id` and `sdr_id` become real FKs.
- The copied name and email columns (`assigned_rep_email`, `assigned_rep_name`, `sdr_name`, …) are dropped; names come from joins.

**Activities: a timeline core plus typed details**
- `activities` keeps `kind`, `occurred_at`, `actor`, `source`, `external_id`, `subject`, `body`, `summary` and `direction`, with UNIQUE(`source`, `external_id`).
- `activity_links` links one activity to any number of accounts, contacts and deals. It uses explicit FK columns and a CHECK that exactly one of them is set.
- `email_messages` holds one canonical row per RFC Message-ID (UNIQUE), with the thread and the from/to/cc/bcc lists.
  - `email_mailbox_links` records which mailboxes saw the message, with the provider message and thread IDs, UNIQUE(`mailbox`, `provider_message_id`).
  - So the shared inbox's copy and a rep's own copy become a single email.
- `calls` unifies Aircall calls and in-app recordings: provider call ID (unique), duration, outcome, transcript, AI disposition and consent time.

**Tasks**
- `tasks.entity_type`/`entity_id` become nullable FKs (`account_id`/`contact_id`/`deal_id`) with a CHECK.
- A partial unique index allows only one open cadence task per enrollment.

**Settings: the JSON row becomes typed tables**
- `pipeline_stages`: the existing keys (including `new_stage_18`) are kept as stable `key` values.
- `role_capabilities`
- `field_options`: event options, sources and close reasons.
- `report_schedules`, plus `report_runs` with UNIQUE(`schedule_id`, `period_key`).
- `integration_connections`: encrypted credentials per provider and user.
- `sync_cursors`
- `app_settings`

**Platform tables**
- `audit_log`: written by a generic row trigger on the core tables, so it records legacy and new writers alike.
- `outbox_events`
- `inbound_events`: the raw webhook inbox, with UNIQUE(`provider`, `event_id`).
- `job_runs`: UNIQUE(`job`, `scheduled_for`).
- `feature_flags`
- `saved_views`

**Engagement**
- `campaign_memberships` holds the Instantly lead ↔ contact ↔ campaign mapping. It replaces the scalar `contacts.instantly_*` fields and the retired `outreach_sequences` table.

**Statuses and time**
- Statuses use check constraints or lookup tables.
- Every timestamp becomes `timestamptz`, converted per table once that table has a single writer.

#### Kept deliberately

- **UUID primary keys.** They let IDs survive the migration, so URLs, notifications and external references stay valid.
- **Uploaded files as `bytea`.** At this size it's simpler than Blob storage and keeps Postgres the only system of record. Revisit above ~2 GB.

#### Not built

- **No runtime custom objects or tenant model.** It's one workspace, and three engineers shouldn't build a metadata engine (see §3).
- **A JSONB `custom_fields` column per core object,** plus a `field_definitions` table, comes **only if** sales ops really needs to add fields without a deploy (open question 10).

### 4.4 Jobs, events and schedules

- **Outbox.**
  - A service writes its domain events (`deal.stage_changed`, `contact.disposition_set`, `activity.logged`, …) into `outbox_events` in the same transaction as the change.
  - A dispatcher hands them to subscribers: notifications, Instantly lead removal, task generation, realtime fan-out, Chat posts.
  - A side effect therefore happens only if the change commits, and happens again safely on retry thanks to idempotency keys.
- **Webhook inbox.** Each handler:
  1. verifies the signature with the provider's own mechanism;
  2. stores the raw payload in `inbound_events`, deduplicated on the provider event ID;
  3. enqueues processing;
  4. returns 200 within milliseconds.

  A replay command reprocesses a single event or a time window.
- **Scheduled work.**
  - Each run is a `job_runs` row keyed by (job, scheduled_for).
  - Reports, digests and reminders claim their row before sending and record per-recipient delivery, so a second worker, a retry or a redeploy can't send twice.
  - Nothing polls "is it time yet?" from JSON.
- **Syncs.**
  - Cursors live in `sync_cursors` and are committed in batches.
  - A Postgres advisory lock per sync key prevents overlap.
  - Dedupe relies on unique keys, never on check-then-insert.
- **Long work never runs in a request.** Imports, Drive indexing, enrichment and transcription are jobs with progress rows the UI polls or receives over SSE.
- **Job runner.** Recommended in §5, and it must support:
  - transactional enqueue;
  - per-key locks;
  - cron schedules without a separate singleton beat;
  - retries with backoff;
  - visible job tables.

### 4.5 Integrations

Every provider lives in `integrations/<provider>/` and follows one template:

| Piece | Rule |
|---|---|
| Client | Typed `httpx` client with explicit timeouts, retries with backoff on 429/5xx, and secrets from the connection record. Never logs bodies that contain PII |
| Webhook | Native verification fails closed in prod, then the inbox, then a job. The response carries no record IDs |
| Sync | Cursor in `sync_cursors`, batch commits, lock, and metrics: lag, items, errors |
| Mapping | External payload → module command, e.g. `calls.record_call(...)` or `email.ingest_message(...)` |
| Outbound | Goes through the outbound gate: a non-prod allowlist plus an idempotency key per action |
| Tests | Recorded fixtures (`respx`) for every payload shape seen in prod, plus signature tests |

Carried over:
- Google: sign-in (beacon.li, plus the beaconli.com / beaconli.co alias auto-link kept by owner decision), Gmail shared inbox and personal sync, Calendar, Drive, Chat;
- Instantly campaigns and webhooks;
- Aircall calls, dialer, recordings and transcription;
- tl;dv and Fireflies;
- RB2B and RecoTap;
- the ClickUp import, non-destructive only;
- web push;
- scheduled reports: weekly digest, the US and India pod call reports (the brief's "US/ROW"), team activity report.

### 4.6 AI features

- **Provider mapping.** One `platform/ai` gateway.
  - **Anthropic** serves the chat, agent and classification features, as today: Zippy, AI tasks, pre-meeting briefs, email and meeting classification.
  - **OpenAI** serves embeddings and Whisper.
  - Model IDs, timeouts and token limits come from config. The brief said "OpenAI: Zippy, AI tasks, briefs", but the code uses Anthropic for those (open question 14).
- **Tracking and limits.**
  - Every call is recorded in `ai_calls`: feature, model, tokens, cost, latency, outcome.
  - Prompts are versioned files.
  - Today's date and the user's time zone are always injected.
  - `max_tokens` stops and tool-argument truncation are handled explicitly.
- **Zippy's tools call the same module services as the UI.**
  - Writes stay behind the confirm card.
  - Reads respect soft deletes.
  - Dialling needs an exact match from a live reply.
- **Knowledge search.** It keeps Drive as the source and indexing as a background job. Vectors move to **pgvector** in the main Postgres (§5). Owner and scope filters become plain SQL instead of point-ID conventions; the October release had to re-key vectors to scoped IDs (release notes, ops step 4).

### 4.7 Search, realtime, files

- **Search.** Postgres full-text search (generated `tsvector` columns with GIN indexes) plus `pg_trgm` for names, emails and domains, behind one `search` query that serves the command palette. No external engine at this size.
- **Realtime.** SSE streams small invalidation messages (`{entity, id, version}`), produced from the outbox after commit.
  - The client invalidates only the matching TanStack Query keys. Today every event makes each open board refetch everything (`hooks/useBoardStream.ts:6-8`).
  - With cookie sessions the browser's native `EventSource` works. Today's bearer token forced a hand-rolled `fetch` stream (`useBoardStream.ts:10-20`).
- **Files.** Uploads stay in Postgres (`bytea`) with size caps and streaming parsing in jobs. Drive-linked documents stay links.

### 4.8 Auth and access

- **Sign-in.** Google OIDC with `state` and PKCE. Sign-in is restricted to beacon.li (`hd` claim plus allowlist), and the beaconli.com / beaconli.co alias auto-link is preserved as an explicit, tested rule (owner decision).
- **Session.** An `HttpOnly`, `Secure`, `SameSite=Lax` cookie with server-side session records in Postgres, revocable per user. It replaces the bearer token in `localStorage`, closing the "any XSS = stolen session" gap. During the transition the API accepts both cookie and bearer.
- **Roles.** Admin, superadmin, AE, SDR, marketing and agency, with **capabilities** (`crm_import`, `manage_team`, `manage_reports`, `run_pre_meeting_intel`, …) stored in `role_capabilities` and checked by one `require(capability)` dependency.
- **Record access stays open inside the team, as decided by the owner.** Anyone can:
  - view, edit or delete any meeting;
  - hard-delete prospects;
  - complete teammates' sequence tasks.

  This lives in one `access_policy` module with tests that assert the open behaviour.
- **Impersonation ("view as").** It's audited, re-checks that the admin is still an active admin on every request, and can't use the target's Google tokens.
- **Machine access.** Inbound integrations (e.g. a future marketing-form intake) get per-integration API keys, stored hashed and scoped to one endpoint.

### 4.9 UX and design: built for the sales and marketing team

**Goal.**
- Everyone opens the CRM and sees what to do next.
- The actions people repeat dozens of times a day take seconds.
- AI help appears where the work is.

The features are the same as today, every one of them ([FEATURES.md](FEATURES.md)). The screens and flows are redesigned.

**Who it's for.** The table below is a starting hypothesis. It gets validated in phase 1 with 30–60 minute shadowing sessions with 2 SDRs, 2 AEs, 1–2 marketers and a manager.

| Role | What fills their day | What the new UI gives them |
|---|---|---|
| SDR | Working prospects through cadence steps; calling, emailing and LinkedIn; logging dispositions; booking meetings and handing off to AEs | **My day**: a queue of due cadence steps, callbacks, new MQLs and tasks.<br>**Call mode**: one prospect at a time, with account context, pre-call intel and recent timeline. Dial through Aircall, record with consent, set the disposition with one key; the next step is scheduled for you and the next prospect loads |
| AE | Keeping deals current; preparing and running meetings; following up; forecasting | **My pipeline**: deals with no next step, stale deals, today's meetings with their briefs.<br>Board and table views with saved filters.<br>A deal page with the timeline, a MEDDPICC panel and stakeholders.<br>Next-step and stage changes that ask inline only for the fields still missing |
| Marketing | Inbound leads, MQL hand-off, events and campaigns, the funnel | **Inbound**: new and unassigned MQLs, hand-off status against the SLA, event and campaign tags, the funnel.<br>Imports with column mapping and a duplicate preview |
| Manager / admin | Coaching, reports, team setup | **Team**: activity against targets per rep and pod, pipeline health, report previews and schedules.<br>All settings in one place. Record history |

**Building blocks, and where each idea comes from**
1. **App shell.**
   - Navigation that adapts to the user's role and capabilities (Studio).
   - A **⌘K command menu** for search and actions (Twenty).
   - A notification centre.
   - The Aircall phone docked so it stays put.
   - Zippy as a side panel.
2. **Every list is a view** (Twenty, EspoCRM).
   - Table, board or calendar layout.
   - Filters, sorting, grouping and a column chooser.
   - Saved and shared views; inline cell editing; bulk actions; export of the current view.
   - The state lives in the URL, so views are shareable links (Cullinan).
3. **One record-page template** for accounts, prospects and deals (Twenty, Frappe, Odoo's chatter):
   - a header with the key facts and the next step;
   - an editable field panel;
   - the **timeline** at the centre: emails, calls with recordings and transcripts, meetings with notes, tasks, notes, stage and field changes;
   - a composer to log a call, write a note, send an email or schedule a task;
   - related lists: people, deals, meetings, documents.
4. **The pipeline board.**
   - Stage columns with per-currency totals.
   - Time-in-stage and stale markers (Odoo, Krayin).
   - Stage gates that ask only for the required fields that are missing.
   - Drag to move.
5. **Fast capture.**
   - Drawers and quick-create instead of jumping between pages.
   - Optimistic updates with undo.
   - One global "someone else changed this" dialog on a 409 (Cullinan).
6. **AI in context, never a separate destination.**
   - Zippy knows the record you're on.
   - Meeting briefs appear on the meeting card and in call mode.
   - Call and email summaries sit in the timeline.
   - Next steps are suggested.
   - Every AI write needs a click to confirm.
7. **Clear states on every screen:** a skeleton while loading, an empty state that offers the next action, an error with a retry. They're built into the kit's table and page templates.
8. **Mobile, for the jobs people do on their phone:**
   - today's meetings and briefs;
   - call and log the disposition;
   - update a next step;
   - tasks and notifications.

   The installable app (PWA) and push stay.
9. **Accessibility.**
   - Keyboard paths for the frequent actions.
   - Focus handling in dialogs.
   - WCAG AA contrast in both light and dark themes.

**Visual language.**
- Studio's tokens (colour, type, radius, spacing), Radix primitives and lucide icons, in light and dark.
- Status colours mean one thing everywhere: MQL, stage, health, disposition.

**Process and quality bar.**
- **Phase 1** produces:
  - the discovery sessions;
  - the tokens and the kit;
  - five page templates: view list, record page, board, dashboard, settings;
  - a clickable prototype of My day, call mode and the deal page, reviewed with users before anything is built.
- **Each module** gets wireframes reviewed with 2–3 users, then the build, then a usability check during its pilot. Every change in behaviour is noted against its FEATURES.md item.
- **Pilot targets.** Today's baseline is measured first:

  | Target | Bar |
  |---|---|
  | Log a call with its disposition | ≤ 10 s |
  | Move a deal to a stage with required fields | ≤ 20 s |
  | Reach the next task from opening the CRM | 1 click |
  | Page interactive on a laptop | < 1.5 s |
  | Lists of 1k+ rows | Virtualised, never blocking |

- **Each module release** gets a short "what changed" note and a 5-minute walkthrough video.
- **Design ownership.** A part-time product designer for phases 1–2 is recommended (open question 9). Without one, engineers build from the templates and the kit.

### 4.10 Frontend

```
frontend/src/
  app/          router, providers, shell (nav, Zippy launcher, Aircall phone, notifications), error pages
  shared/ui/    design system: tokens, Button, Input, Select, Combobox, DatePicker, Dialog, Drawer, Tabs,
                Table (virtualised), Toast, Badge, Avatar, EmptyState, ErrorState, Skeleton, Chart wrappers
  shared/api/   generated client + TanStack Query hooks + query keys (never edited by hand)
  shared/lib/   dates (workspace time zone), money (per currency), formatting, safeHref, permissions
  features/     accounts/ prospects/ deals/ pipeline/ tasks/ sequences/ calls/ email/ meetings/ assistant/
                reports/ analytics/ marketing/ admin/  — each: routes, components, hooks, schemas
  legacy/       today's pages, deleted route by route
```

- **One SPA during the migration.** The new shell hosts both new and legacy routes. Global widgets (the Aircall phone, Zippy, notifications) live in the shell and survive navigation, which matters to SDRs who are on a call. The phone is mounted globally today (`App.tsx:98`), and two SPAs would reload it on every cross-app link.
- **Server state goes through TanStack Query only, with no fetching in `useEffect`.**
  - Mutations invalidate by query key.
  - Optimistic updates are used where the server enforces versions.
  - Loading and error states are mandatory, so a failed load shows an error and a retry, never empty data.
- **Forms** use react-hook-form with zod schemas generated from OpenAPI.
- **Filters** live in URL search params, with saved views on the server.
- **Styling** uses Tailwind tokens (colour, spacing, radius, typography) through design-system components, over accessible primitives: dialogs and drawers with focus trap, Escape and `aria-modal` by default.
- **Lint as architecture.**
  - Boundaries: a feature may import only `shared/*` and itself.
  - `max-lines` 300.
  - No inline `style` (CSS variables excepted), no hex literals, no `any`.
  - `exhaustive-deps` is an error.
  - The new code starts at zero warnings, and legacy keeps today's ratchet until it's deleted.
- **Performance.** Route-level code splitting; the rich-text editor, charts and drawer tabs are lazy-loaded; long lists are virtualised.

### 4.11 Testing

| Layer | Tooling | Gate |
|---|---|---|
| Domain rules (scoring, stage gates, cadence timing, report definitions) | pytest, pure functions | CI |
| Services and repositories | pytest against **real Postgres** (testcontainers locally, a service container in CI), a transaction rolled back per test, factories | CI; coverage ≥ 80% on `modules/` |
| Migrations | upgrade from the baseline on an empty DB **and** on an anonymised prod-shaped seed; schema diff against the models | CI |
| Data migrations | each backfill has a reconciliation test (counts, checksums, orphans) | CI, plus rehearsal (§7.3) |
| API contract | OpenAPI snapshot committed; the generated client must be current; `schemathesis` smoke on list and detail routes | CI |
| Integrations | recorded payload fixtures, signature verification, idempotency (each webhook delivered twice) | CI |
| Frontend units and components | Vitest + Testing Library + MSW handlers generated from OpenAPI | CI (today vitest isn't run in CI) |
| End-to-end | Playwright against the compose stack: sign-in, pipeline move, prospect call + disposition, sequence step, meeting + brief, Zippy confirm, report preview | CI on main; nightly on staging |
| Parity | golden-master comparisons of legacy and new outputs on the same snapshot (reports, analytics, board cards) | per module cutover |

### 4.12 Observability

- **Logs.** Structured JSON with `request_id`, `user_id`, `job_run_id` and `inbound_event_id` correlation, and no PII bodies.
- **Errors.** Sentry for backend and frontend errors; `sentry-sdk` is already a dependency.
- **Traces.** OpenTelemetry for FastAPI, SQLAlchemy, httpx and jobs, with the browser sending a `traceparent` on every request (Cullinan's pattern).
  - Export to the same shape as Bao's monitoring chart: OTel Collector → Tempo, Prometheus, Grafana (`infra/monitoring`).
  - If the AKS platform already provides Azure Managed Prometheus and Grafana, use that instead (open question 16).
- **Metrics** (Prometheus, already instrumented):
  - request latency and errors;
  - job duration and failures;
  - sync lag per mailbox or provider;
  - webhook verify failures;
  - outbox backlog;
  - AI cost per feature.
- **System Health page.** Driven by `job_runs` and `sync_cursors`, where failures count as failures, with alerts to a Google Chat space.
- **Database.** `pg_stat_statements` turned on, and slow-query logging.

### 4.13 Deploy, config and secrets

- **One Helm chart.** It deploys staging and prod with per-environment values in git.
  - Workloads: `api`, `worker` (2+), `web`.
  - No beat singleton, if the job runner provides schedules (§5).
  - Migrations run once per release as a pre-upgrade Job holding an advisory lock, not as an init container on every API replica.
- **Images are built only by CI** (GitHub Actions) from a merged commit, tagged with the git SHA and pushed to ACR. Deploys run from CI: staging automatically, prod with a manual approval step. No laptop builds or laptop values files.
- **Secrets** live in per-environment values files in git, encrypted with sops using an Azure Key Vault key. That follows Bao's `.sops.yaml` and `infra/Makefile` practice.
  - They're rendered into Secrets with a `checksum/secret` annotation, and never baked into images.
  - Startup fails closed in prod if a required secret or allowlist is missing.
  - The Key Vault CSI driver is an acceptable alternative if the platform already runs it.
- **Postgres** moves off `bitnamilegacy`. Recommended: Azure Database for PostgreSQL Flexible Server with PITR and automated backups. The in-cluster alternative is CloudNativePG with maintained images and WAL archiving to Blob.

---

## 5. Tech stack

**One recommendation per concern.**
- The guiding rule is to change the architecture and keep the languages, because the strangler runs the new code in the same process as the legacy code.
- That rules out switching to Node, which is what Bao uses (and Twenty), or to Next.js, which is what Cullinan uses.

| Concern | Choice | Why | Not chosen |
|---|---|---|---|
| Backend language | **Python 3.12** (3.13 once the image is validated) | The team writes it today. Domain rules port 1:1. It's strong for AI, documents and scraping. In-process strangling needs the same runtime | Node/NestJS (Bao, Twenty): rewrites every rule in a new language and loses in-process delegation |
| Web framework | **FastAPI** | Already in use. OpenAPI generation feeds the TS client | Django: good admin and ORM, but a second framework beside FastAPI during the strangler |
| ORM and contracts | **SQLAlchemy 2.0 typed models (`Mapped[...]`) + Pydantic v2 schemas** (`extra="forbid"`, explicit response models) | Separates storage from the API contract. SQLModel's shared table/API classes are how `qualification: Any` and 60-column read models crept in | SQLModel |
| DB driver | **asyncpg** (unchanged) | No driver churn while legacy and new code share sessions | psycopg 3: only needed for in-transaction enqueue, and the outbox covers that |
| Migrations | **Alembic**, one chain, squashed baseline at 151 (§7.3). Expand/contract only; `CREATE INDEX CONCURRENTLY`; CI runs `upgrade head` + `alembic check` | Known tool. Bao has no migration framework at all, which isn't a model to follow | — |
| Database | **PostgreSQL 16+, managed (Azure Database for PostgreSQL Flexible Server)** with `pg_trgm`, `vector` and `pg_stat_statements` | PITR, patching, backups. Replaces `bitnamilegacy` | In-cluster Bitnami (unmaintained). CloudNativePG is the fallback if managed isn't allowed |
| Jobs and schedules | **Procrastinate** (Postgres-backed queue, MIT) | • Native **async** tasks: the CRM's Celery runs async code through a copy-pasted event-loop shim (`app/tasks/_runner.py`).<br>• Cron schedules deduplicated across workers, so no beat singleton and no `Recreate` dance.<br>• Locks and queueing locks built in.<br>• Jobs are SQL rows you can query.<br>• Retries with backoff.<br>• One fewer critical broker | **Celery** stays for legacy jobs until each module moves. It's also the documented **fallback** if the phase-1 spike fails, because the outbox, inbox and `job_runs` design (§4.4) is runner-agnostic. Temporal, or Bao-style custom engines: far too heavy |
| Events | **Transactional outbox** table + dispatcher (LISTEN/NOTIFY + sweep) | A side effect fires only if its change committed. This fixes the Bao-style "saved but never dispatched" window too | Publishing to a broker inside the request |
| Cache, pub/sub, ephemeral | **Redis** (maintained image or Azure Cache for Redis) | SSE fan-out, rate limits, one-time login codes | Redis as the job broker |
| Search | **Postgres FTS + `pg_trgm`** | Plenty at 10k-row scale. Consistent with the data | Elastic, Typesense, Meilisearch |
| Vectors | **pgvector** in the same Postgres | Owner and scope filters become SQL. One fewer stateful service | Qdrant (kept until the switch in phase 4) |
| LLMs | **Anthropic SDK** (chat, agents, classification) + **OpenAI SDK** (embeddings, Whisper) behind `platform/ai` | Matches today's code. A single place for model IDs, cost and timeouts | LangChain-style frameworks: an abstraction we'd fight |
| HTTP clients | **httpx** + **tenacity**; recorded fixtures via **respx** | Explicit timeouts and retries | `requests` |
| Code health | **ruff** (strict set), **pyright** strict on `gtm/`, **import-linter** contracts | Boundaries and types enforced, not documented | Docs-only conventions (both Studio repos drift) |
| Backend tests | **pytest**, **testcontainers-postgres** (CI service container), **polyfactory**, **schemathesis** smoke | Real-DB tests are where the CRM's bugs were | Mocked sessions |
| Frontend core | **React 19 + TypeScript strict + Vite**, **React Router 7** (data routers, lazy routes, route error boundaries) | One SPA hosts legacy pages during the strangler, and they already use React Router | TanStack Router (can't host the legacy React Router pages in one SPA). Next.js (no SSR need; Cullinan's BFF is what we avoid) |
| Server state | **TanStack Query v5** with `queryOptions` factories and hierarchical keys | Cullinan's hook-factory idea, with better mutations and invalidation | SWR (Cullinan), hand-rolled `cachedFetch` (today) |
| API client | **orval**: TanStack Query hooks + zod schemas + MSW mocks from OpenAPI, regenerated in CI | One source of truth, from the server through UI mocks | Hand-written clients (today, and in Cullinan) |
| UI kit and styling | **Tailwind v4** tokens in the theme + **Radix** primitives (shadcn/ui-style, owned in `shared/ui`), **lucide**, `cn()`; **TanStack Table** + **TanStack Virtual**; **react-hook-form + zod**; **Recharts**; **TipTap** (lazy) | Accessible dialogs and drawers by default. Matches Studio's primitives and icons. Already in the CRM's dependencies | MUI (Cullinan's legacy `cui`), Formik + Yup |
| Frontend tests | **Vitest + Testing Library + MSW**; **Playwright** with a seeded `storageState` | Gated in CI from day one | Jest (Cullinan) |
| Errors and telemetry | **Sentry** (FE + BE), **OpenTelemetry** traces with browser `traceparent`, **Prometheus** metrics, Grafana dashboards | Neither Studio repo reports errors. The CRM already depends on `sentry-sdk` and the Prometheus instrumentator | Session replay |
| Delivery | **GitHub Actions** → ACR (git-SHA tags) → **one Helm chart** → AKS. Values in git, **sops-encrypted with an Azure Key Vault key** (Bao's practice). A Makefile with required vars and `diff` before `upgrade`. Prod deploys need an approval | Reproducible deploys from git, with no laptop values files | Raw manifests. Unpinned `latest` tags (today's staging chart) |

---

## 6. Features: parity, improvements and new ones

### 6.1 The parity contract

[FEATURES.md](FEATURES.md) is the acceptance checklist:
- every user-facing feature found in today's code (about 1,440 live and 100 dormant), with an ID, the source file, the API it uses, and its target module and phase;
- the backend half: all 388 routes, 21 beat entries, 33 Celery tasks and 5 webhooks, generated from source ([research/api-and-jobs-inventory.md](research/api-and-jobs-inventory.md)).

Rules:
1. **Every item has a home** in a new module before that module's build starts.
2. **An item may change behaviour, but it can't disappear.** Each change is written next to the item and approved during the pilot.
3. **Dormant features come back too,** behind the same off-by-default switches as today. That covers the system-task generators behind `ENABLE_SYSTEM_TASKS` and the UI hidden behind `SHOW_*` flags. They're scheduled in phases 4–5.
4. **Legacy code is deleted only after verification.** A module's legacy code goes once a pilot user has checked off all its items in the new UI.
5. **The inventory is refreshed before phase 1.** It's regenerated and diffed to catch anything added in the meantime. The legacy freeze keeps that diff small.

### 6.2 Improvements to existing features (inside the rewrite, no extra phase)

| Area | Today | In the rewrite | Borrowed from |
|---|---|---|---|
| **Timeline** | Each activity links to at most one deal and one contact, so deal timelines are inferred through `deal_contacts` | • One timeline per account, prospect and deal, fed by every channel.<br>• An email or call shows on every record it involves. | Twenty |
| **Email** | One activity per Message-ID, enforced by check-then-insert on a non-unique column. October stopped the per-mailbox duplicates (`services/personal_email_sync.py:732`); the unique index is still a follow-up in the release notes | • One email per Message-ID across all mailboxes, with threads.<br>• Participants matched on all their addresses.<br>• Per-mailbox sync health with a "Reconnect" button. | Twenty, Odoo, Bao |
| **Meetings** | Calendar sync re-reads a 60-day window on every run (`clients/google_calendar.py:8`). Cancellations and declines were wired up in October | • Incremental sync tokens, with a full resync when a token expires.<br>• Cancelled meetings never get briefs.<br>• tl;dv/Fireflies notes attach by provider or iCal ID, with a scheduled backfill. | Odoo, Twenty |
| **Calls** | Calls are matched to prospects by a last-9-digits suffix computed inside every query (`webhooks.py:204-224`). The SDR call flow is a drawer inside a 6.5k-line page | • Numbers stored normalised (E.164) with an indexed digits column covering every phone on a prospect.<br>• Calls appear on every related record.<br>• Recording, transcript and AI disposition in one place.<br>• A first-class **call mode** (§4.9). | Frappe |
| **Sequences** | Stop rules were patched path by path in October | • One set of stop rules (reply, DNC, meeting booked, bounce, unsubscribe).<br>• Waits keyed to the thread or record.<br>• Due steps shown in **My day**. | Frappe |
| **Pipeline** | No time-in-stage; currency totals fixed only in October | • Per-currency and weighted totals.<br>• Time-in-stage and stale markers.<br>• Stage gates configured in settings. | Odoo, Krayin, EspoCRM |
| **MEDDPICC** | One JSON blob that concurrent edits overwrite | One row per dimension, with history and versioned edits | Bao (409), Odoo tracking |
| **Imports** | At least three separate import paths: prospect CSV (`contacts.py:916`), account-sourcing upload (`account_sourcing.py:1667`), bulk reassignment upload | One import wizard for accounts, prospects and events:<br>• column mapping saved per source;<br>• a preview that flags duplicates;<br>• a test run, an error report and "revert this import". | Odoo, EspoCRM, Krayin |
| **Duplicates** | Accounts can be merged (`account_sourcing.py:2572`); prospects and deals can't | • Duplicate rules per entity, with a duplicates queue.<br>• Merge for accounts, prospects and deals, with history. | Odoo, EspoCRM |
| **Search** | A global search modal over ILIKE queries (`endpoints/global_search.py`) | ⌘K search across every record type with prefix match, plus actions and jump-to-field | Atomic, Twenty, Studio |
| **Lists** | Filters kept in `localStorage` | • Saved and shared views.<br>• Filters in the URL.<br>• Export of the current view. | Twenty, Cullinan |
| **History** | Only stage, account status and disposition have history tables | • Field history on every record ("who changed this, when").<br>• Restore of a previous value. | Odoo, Bao |
| **Reports** | The dashboard and scorecard engines share a metric dictionary (`services/metric_definitions.py`), but the weekly digest computes its own numbers (`services/weekly_digest.py`). Only a few numbers drill down (e.g. `/analytics/sales-activity-drilldown`) | • One metrics layer.<br>• Every number drills down to the records behind it.<br>• Report preview, a test send and a delivery log per recipient. | — |
| **Notifications** | Channels are hard-wired; no per-user preferences | A notification centre, with preferences per event and per channel (in-app, push, email, Chat) | — |
| **Zippy** | A separate panel; writes go behind confirm cards since October | • A side panel that knows the current record.<br>• Tools run through the module services.<br>• Cost tracking.<br>• A **regression suite** of scenario tests for prompts and tools (Agent Studio's playground and regression idea). | Studio |
| **Integrations admin** | Settings are scattered; job health shows only what each job reports about itself | One Integrations page:<br>• connection health (ok, degraded, needs re-auth);<br>• sync lag;<br>• last error;<br>• webhook failures;<br>• replay. | Bao, Twenty |
| **Enrichment** | Values can be overwritten; provenance is shown only in places (`ProvenanceBar`) | • Provenance for every value.<br>• A write policy per field, so manual edits win. | Frappe |
| **Sales content** | Battlecards, sales resources and the Data Room are three separate features | One searchable "Sales library" (keyword + semantic) that also grounds Zippy. Each feature stays recognisable as a section | Studio's Knowledge Studio |

### 6.3 New features (beyond parity; each needs the owner's go-ahead)

**Tier 1: recommended, and cheap once phases 1–3 have landed**

| # | Feature | Value | Effort | When |
|---|---|---|---|---|
| N1 | **Marketing lead intake**, from marketing's 2026-10-21 asks (detailed below the table) | Removes the manual sheet and CSV work; warm leads stop going cold | 4–6 ew | Phase 4 (marketing module) |
| N2 | **Automation rules** (owner request, 2026-10-27: "AEs and SDRs can build, automate and configure"):<br>• Triggers: record created or changed (with before/after filters), stage change, disposition, time-based, inbound event.<br>• Actions: create task, notify, assign, update field, start or stop a sequence, post to Chat, call a webhook.<br>• Personal rules (a rep's own records) and team rules (admins, sales ops), started from ready-made templates such as "no touch in 7 days → task".<br>• Safeguards: kill switch, recursion limit, auto-disable after repeated failures, dry run, run log | Reps and sales ops change routine follow-ups without a deploy. Many hard-coded "effects" become visible rules | ~4 ew | Events and picklists now; the rule builder after M3 |
| N3 | **Outbound webhooks + scoped API keys + published OpenAPI** | Studio workflows, Zapier/Make and scripts can react to CRM events and write back safely | ~2 ew | Phases 1–2 (platform) |
| N4 | **Email templates and snippets** with merge fields, personal and shared (not found in today's code) | Faster, more consistent manual emails and replies | 1–2 ew | Phase 3 |
| N5 | **One transparent score** for accounts and prospects: ICP fit + intent (RB2B, RecoTap) + engagement, with a "why" | Orders My day and the call queue by who is most likely to convert | 2–3 ew | Phase 4 |
| N6 | **Data-quality centre** with one-click fixes, listing:<br>• duplicates;<br>• records missing an owner;<br>• deals without an account;<br>• prospects without an email or phone;<br>• bounced addresses | Keeps reports trustworthy without engineering clean-ups | ~2 ew | Phase 5 |
| N7 | **Zippy analytics Q&A**: a read-only, time-limited SQL tool over reporting views | Answers questions like "MQLs from events last month by SDR" with a table and a link to the matching view | 1–2 ew | Phases 4–5 |
| N8 | **Forward-to-log**: forward any email (received mail, mail from a phone) to the Zippy mailbox, and the parsed original is logged on the right records. This extends today's CC-to-Zippy capture and per-record "Zippy ID" aliases (`services/zippy_tagging.py`, `email_cc_alias`) | Every customer email can reach the CRM, not just the ones a rep remembered to CC | ~1 ew | Phase 3 |

**N1 in detail.** The six asks are:
- **a.** One inbound API for the website forms (Framer → handler → CRM), with a source field, `@beacon.li` test entries skipped, and an optional marketing approval before a deal is created.
- **b.** LinkedIn Lead Gen forms → CRM through the same API, via a Studio cron workflow or a Zapier/Make bridge. LinkedIn data stays out of AI steps, per LinkedIn's developer policy.
- **c.** Event and webinar CSVs in any layout, imported with AI-suggested column mapping. Each lead is set to MQL, attached to an existing account, and an MQL deal is opened.
- **d.** A **lifecycle stage** on prospects, which doesn't exist today, plus an MQL queue in the Inbound home.
- **e.** Rule-based or round-robin MQL → SDR assignment, with rules marketing can edit.
- **f.** The existing 24 h "no activity yet" reminder generalised into configurable SLAs with escalation.

**Tier 2: after parity (M6), if wanted**

| # | Feature | Note |
|---|---|---|
| N9 | Custom fields: JSONB plus a definition registry, with hot fields promoted to columns | Only if sales ops needs it (open question 10) |
| N10 | Several pipelines (renewals, partnerships), with stage → status mapping | EspoCRM 10's model |
| N11 | Win/loss analysis with reasons and trends; forecast categories with weekly snapshots | Builds on the history tables |
| N12 | Call coaching from transcripts: talk time, objections, next steps per rep, plus a manager review queue | Uses the existing transcripts and AI gateway |
| N13 | **Closed-won hand-off to Implementation Studio**: a won deal creates a Studio project carrying the deal's context | Dogfoods Beacon's own product; needs Studio's API |
| N14 | **Zippy in the Beacon Bar**: CRM tools exposed as Agent Studio tools | Dogfooding. Needs a security review of the Studio integration points first (§2) |
| N15 | **Onboard reps to the redesign with Beacon's DAP Studio**: product tours, tooltips, in-app surveys | Dogfooding; also feeds the pilot's feedback loop |

Tier 1 totals 17–22 ew if all of it is taken. It's **not** included in the §8 estimate, and each item is scheduled only after the owner says yes.

### 6.4 Prospecting and enrichment (owner request, 2026-10-27)

Today the CRM can enrich accounts it is given, from a CSV or by hand, but it can't **find** new companies or the right people at them, and lead intake is manual. The new Accounts and Prospects modules make this first-class.

| Capability | What it does | Built with |
|---|---|---|
| **Find companies** | Search by ICP criteria: industry, size, region, keywords, technologies, funding.<br>• Results show which companies are already in the CRM (matched on domain).<br>• Selected companies are added as accounts with an ICP score, in one step. | A provider interface with Apollo organization search first. A clearly labelled demo provider for local and staging, where there are no keys |
| **Find people** | At a target account, search by title, seniority and department.<br>• Results show who is already a prospect (matched on email or LinkedIn).<br>• Selected people are added as prospects with an owner. | Apollo people search; email lookup and verification through Hunter |
| **Enrich** | A waterfall per field: Apollo → Hunter → BuiltWith → web research.<br>• Every value keeps its source and date.<br>• Manual edits are never overwritten.<br>• Re-enrichment runs as a background job with progress. | Today's providers (`app/clients/apollo.py`, `hunter.py`, `builtwith.py`), behind one interface |
| **Spend guardrails** | Dedupe before any credit is spent; per-provider budgets with a warning; results cached by domain | `enrichment_runs` with per-provider cost |
| **Lead intake** | Inbound forms, LinkedIn lead forms, event CSVs and intent signals (RB2B visitors, RecoTap surges) land in one **lead inbox** to accept, assign or reject | The N1 asks (§6.3) plus the existing RB2B and RecoTap feeds |

LinkedIn member data stays out of AI steps, per LinkedIn's developer policy. Provider terms decide what may be stored and for how long.

## 7. Migration and cutover

### 7.1 Options weighed

| Criterion | Big-bang (new system, one cutover) | **Strangler on the same DB (recommended)** | Refactor in place | Adopt an OSS CRM |
|---|---|---|---|---|
| Prod data risk | One large ETL. Rehearsable, but rollback is hard once users write to the new system | Small, reversible steps. Rows stay where they are, and IDs never change | Low | High: the data is mapped into a foreign schema |
| Behaviour parity | Discovered all at once at cutover | Per module, with shadow comparisons and pilot users | n/a | Beacon features rebuilt as extensions |
| Integration continuity | Everything flips at once: OAuth tokens, Gmail cursors, 5 webhooks, schedules | One provider at a time, on unchanged URLs | n/a | Everything re-implemented |
| Time to first value | Months (at cutover) | ~9 weeks (M1) | Immediate but small | Months |
| Total effort | Lowest raw build cost, **plus** a months-long feature freeze or building features twice | +15–25% "coexistence tax" (adapters, flags, dual reads) | Lowest per step; never reaches a clean structure, because there are no seams in 2,000-line functions | High, plus the cost of keeping a fork current |
| End-state quality | Cleanest schema on day one | Same end state, reached by contract steps | Inherits today's shape | Depends on the platform |
| Fit for 2–3 engineers | Poor: dual maintenance and a single high-stakes weekend | Good | Good | Poor: new stack and a large surface |

The data is small enough that a big-bang **data** move is easy. What makes big-bang wrong here is behaviour and integration risk on a system 23 people use every day, while the old system keeps changing (174 commits in October alone).

### 7.2 How the old and new code coexist

- **Same process, same images.**
  - The new backend package `gtm` is mounted into the running FastAPI app under `/api/v2`, and its jobs run in the same worker image.
  - Legacy routes for a module are deleted after the module has moved and been signed off (§7.4, step 7).
  - Until then, legacy code that writes a moved module's tables must **call the new service** instead of writing directly ("branch by abstraction"). That keeps a single writer per table and one set of side effects.
- **Import rules.** `gtm` must never import `app`; `app` may import `gtm` services. Requests are handled entirely by one side.
  - When legacy code delegates, it passes IDs rather than ORM objects and shares the request's session and transaction.
  - The delegation helper expires the legacy objects afterwards, so no stale legacy object can write back over the new service's changes.
  - The new typed models and the legacy SQLModel classes map the same tables on separate metadata. Only the new metadata drives Alembic.
- **Frontend.** The new shell hosts the legacy pages.
  - Moving a route is a router change behind the module's flag. Pilot users see the redesigned page first, then everyone.
  - The old page is deleted once the module is signed off.
- **Feature flags.** `feature_flags` (per user or role) gate each new module for pilot users first. Turning the flag off restores the legacy route until that module's legacy code is deleted.
- **Legacy freeze.**
  - CI blocks new migrations in the legacy `alembic/` folder.
  - Legacy code gets bug fixes only. New features are built in `gtm` (owner policy, open question 2).
- **Why not a separate new service behind a path router?** It means two deployables, a gateway that isn't in our charts, shared-session plumbing and HTTP calls from legacy to new code. It also loses in-process delegation, and that is the mechanism that keeps one writer per table.

### 7.3 Data migration

**Principles**
1. Postgres stays the single system of record. Nothing is copied to a second database, and every change happens in place.
2. Every step follows the same cycle:
   - **expand**: additive DDL only (new tables and nullable columns; indexes built `CONCURRENTLY`);
   - **backfill**: an idempotent, batched job;
   - **switch reads**: behind a flag;
   - **contract**: drop the old structures, only after every writer has moved and the module has been stable for ≥ 2 weeks.
3. IDs never change, and table names stay unless a rename really pays for itself.
4. Each step is rehearsed first on a **restored copy of prod** in an isolated `gtm-rehearsal` namespace, where the outbound gate blocks all sends, access is restricted and the namespace self-destructs. The rehearsal records timings and a reconciliation report. Staging can't do this job, because its data is synthetic.
5. In prod, each step runs:
   - after a fresh `pg_dump -Fc` that has been restored and checked;
   - within PITR coverage, once the managed Postgres is in place;
   - in a low-traffic window (the team is in IST and US time zones; pick 04:00–05:00 UTC on weekdays), with the reconciliation report attached to the release.

**Step 0: baseline the migration chain**
1. Generate `0001_baseline` from prod's schema at revision 151 (`pg_dump --schema-only`, reviewed).
2. Prove it equivalent: build one DB from `001→151` and one from the baseline, then diff the schemas until there's no difference.
3. Stamp staging and prod with `alembic stamp 0001_baseline`. This is a metadata-only change, done in a release window.
4. The new typed models are generated from the same schema and then curated, and CI checks them against the migrations.

**Migration ledger.** Each row ships as a module's expand/backfill/contract set:

| # | Change | Backfill rule | Contract when |
|---|---|---|---|
| D1 | `audit_log` + trigger on core tables | — | Never (on from phase 1) |
| D2 | Unique keys:<br>• contact email (normalised, live rows);<br>• `account_domains`;<br>• `activities(source, external_id)`;<br>• `email_messages(message_id)` and `email_mailbox_links(mailbox, provider_message_id)`;<br>• one open cadence task per enrollment;<br>• one active enrollment per contact+sequence | Dedupe scripts first, with a report the owner approves and losers merged rather than deleted | — |
| D3 | `workspace_settings` blobs → typed tables | Copy from JSON. `report_runs` for the current period is seeded from the old send claims, so the new scheduler doesn't resend a report already sent this period | When no legacy code reads the blobs |
| D4 | `pipeline_stages` + `deals.stage_id` | Map today's keys 1:1, `new_stage_*` included. Labels unchanged | After the pipeline module moves |
| D5 | Ownership FKs; drop copied names | Orphan check on `sdr_id`, then add the FK | After prospects and accounts move |
| D6 | Activities → `activity_links`, `email_messages`, `calls` | • Links from `deal_id`/`contact_id` plus the derived account.<br>• Email recipients parsed into arrays.<br>• `call_recordings` + call activities merged by call ID.<br>• Deal links inferred through `deal_contacts`, flagged as `inferred` | After the timeline, email and calls modules move |
| D7 | `tasks` explicit FKs | From `entity_type`/`entity_id`. Unknown types go to a quarantine report | After the tasks module moves |
| D8 | MEDDPICC rows | Split `deals.qualification` JSON per dimension, keeping evidence and notes | After the deals module moves |
| D9 | `campaign_memberships` | From `contacts.instantly_*` and `outreach_sequences` | After the sequences/Instantly module moves |
| D10 | `meeting_attendees`, `meeting_notes` | From the JSONB attendees and transcript fields | After the meetings module moves |
| D11 | `timestamptz` | `ALTER … TYPE timestamptz USING col AT TIME ZONE 'UTC'`, per table, once it has a single writer | Same release |
| D12 | Vectors in pgvector | Re-index from Drive in the background, then switch search once coverage matches | Retire Qdrant |
| D13 | `companies.opp_*` fields | **Needs a decision**: fold into deals, or drop if unused (open question 12) | — |

**Reconciliation, run for every step and at the end of each phase**
- **Entity counts** against the pre-step baseline (live and soft-deleted separately), for every major entity: deals, accounts, prospects, activities, call recordings, meetings, tasks, users, and the per-type activity counts.
- **Referential integrity:** zero orphaned links, every FK valid, zero duplicates on each new unique key.
- **Content checksums** per row of key columns: deal amount and currency, stage, owner, prospect email, account domain, task status and due date, meeting time.
- **Business totals:**
  - pipeline value per currency and stage;
  - prospects per status and owner;
  - activities per rep, week and type (the input to reports);
  - the open-task count per user (the badge).

  The legacy and new code must agree on every total.
- **Report snapshots:** the weekly digest, pod call reports and team activity report rendered by both legacy and new code for the same period. Any difference is either a documented definition change or a bug.

**Backups and rollback**
- **Before any step:** an automated nightly dump to Blob (14 daily and 8 weekly copies), plus a pre-step dump that has been restored and checked.
- **During expand and backfill:** additive only. Rollback means switching the flag off, then optionally dropping the new tables.
- **After a contract step:** rollback means a restore. That's why the contract steps are batched, scheduled, and preceded by a fresh dump and a 2-week stability window.

### 7.4 Module cutover playbook

Every module follows the same eight steps:

1. **Build** the new module behind a flag, with its parity tests and a backfill rehearsed on a prod snapshot.
2. **Release dark.** The code ships with the flag off; expand migrations and backfill run, and the reconciliation report is attached.
3. **Shadow.** For read endpoints, sampled requests run on both sides and the differences are logged. Mismatches are fixed or documented.
4. **Pilot.** Enable for the owner plus 2–3 reps for ≥ 3 business days, watching errors, job health and feedback.
   - Pilot users tick every FEATURES.md item the module owns.
   - They run the task-time checks from §4.9.
   - Each change in behaviour gets approved.
5. **Go live for everyone.** The legacy route redirects to the new page, and legacy writers delegate to the new service.
6. **Move jobs and webhooks** for the module. Each job is owned by exactly one side, recorded in a job-ownership registry checked at enqueue time, so the same job can't run in both.
7. **Delete legacy code** for the module (pages, routes, tasks, models) once it has been stable for 1–2 weeks and every FEATURES.md item it owns is ticked.
8. **Contract** migrations in the next scheduled contract window.

### 7.5 Integration cutover

| Integration | State to carry over | Method | Gap and duplicate protection |
|---|---|---|---|
| Google sign-in | OAuth client, users, alias rule | **Same OAuth client and callback paths**, so no re-consent is needed | Session table; old bearer tokens accepted until they expire |
| Gmail shared inbox | Refresh token (`workspace_settings`), history cursor | Move into `integration_connections` (re-encrypted) and `sync_cursors` | One email per Message-ID across mailboxes; a 24 h overlap on the first new run |
| Gmail personal (per rep) | `user_email_connections` tokens and cursors | Same | Same; shared-inbox copies deduplicated by Message-ID |
| Google Calendar | Tokens, event IDs | Same; cancellations and declines now update meetings | UNIQUE(calendar, event_id) |
| Instantly | API key, webhook registration, lead/campaign IDs | Same URL; inbox; `ensure_webhook` registers the secret header | Unique event key; lead operations idempotent |
| Aircall | API credentials, webhook token, dialer widget | Same URL; widget hosted in the new shell | UNIQUE(provider, call_id) |
| tl;dv / Fireflies | Keys, secrets, polling cursor | Same URLs; cursor table; transcript-ready re-sync | UNIQUE(provider, meeting_id) |
| RB2B / RecoTap | Secret or credentials, schedules | Same URL; RecoTap jobs on `job_runs` | Idempotent upserts |
| ClickUp import | — | Non-destructive importer, keyed by `external_source_id`, or retired (audit) | Unique external keys |
| Drive knowledge | Index state | Background rebuild into pgvector; search switches when complete | Owner/scope columns |
| Google Chat, web push | Space IDs, VAPID keys, subscriptions | Keep the VAPID keys, so nobody has to resubscribe | Idempotency key per post or notification |
| Scheduled reports | Schedules, recipients, sent claims | `report_schedules`/`report_runs`, seeded with the current period's claims | UNIQUE(schedule, period) |

### 7.6 Decommission

When the last module moves:
- delete `app/`, the legacy frontend folders and the legacy Celery tasks;
- run the final contract window;
- remove the second chart and dead config;
- tag the release and update `AGENTS.md`/`CLAUDE.md` for the new layout.

Track **legacy lines of code** weekly as the headline progress metric.

Which classic routes still have a caller, and which have none, is mapped in [research/classic-callers.md](research/classic-callers.md) (regenerate it with `tools/classic_callers.py`).

---

## 8. Roadmap

**Assumptions.**
- Effort is in engineer-weeks (ew), for engineers who know the domain and work AI-assisted, as today.
- A part-time designer joins for phases 1–2.
- The ranges are rough. They cover **full parity**: every FEATURES.md item, dormant ones included, and the redesign.
- They exclude the new features in §6.3.

| Phase | Scope | Milestone | Effort |
|---|---|---|---|
| **0. Safety net** (2–3 wks) | • Merge PRs #17/#18 (owned elsewhere).<br>• Postgres off `bitnamilegacy`, with PITR, nightly backups and a restore drill.<br>• One chart; CI-built SHA images and CI deploys; sops-encrypted values.<br>• Sentry and `pg_stat_statements`.<br>• Usage data (route hits, job runs, table activity) to order the work and feed UX discovery. **Nothing is dropped.**<br>• Legacy schema freeze in CI; FEATURES.md refreshed | **M0:** restore drill passes; prod deployed from CI | 4–5 ew |
| **1. Foundations and design system** (6–7 wks) | **Backend:**<br>• `gtm` skeleton, config, DB, baseline and stamp, typed models, module template, import-linter.<br>• Errors and pagination.<br>• Auth: OIDC, cookie sessions, capabilities, alias rule, impersonation.<br>• Audit trigger; outbox, inbox and `job_runs`, with a one-week Procrastinate spike first (Celery is the fallback); outbound gate; AI gateway.<br>• Real-DB test harness and CI gates.<br>**Frontend:** shell with role-aware nav, ⌘K and global widgets; the kit on Studio's tokens; the five page templates; generated client and query layer; Playwright smoke.<br>**UX:** discovery sessions, plus a clickable prototype of My day, call mode and the deal page reviewed with users | **M1:** new shell live for everyone; cookie sessions; audit log on; **My day** for pilot users | 13–16 ew |
| **2. Core records** (7–9 wks) | • **Accounts**, built first as the reference module: domains, merge, provenance, **find companies** and enrichment (§6.4).<br>• **Prospects:** views, record page, edit, import/export, duplicates, **find people** and contact enrichment.<br>• **Deals and pipeline:** board, record page, stage gates, MEDDPICC rows, time-in-stage.<br>• Timeline read model (D6), ⌘K search, ownership and assignments, saved views, realtime invalidation | **M2:** Accounts, Prospects and Pipeline redesigned and live for all; their legacy pages deleted | 18–23 ew |
| **3. Engagement** (8–10 wks) | • Tasks and My day.<br>• Sequences and cadences with one set of stop rules.<br>• Instantly: inbox, memberships, per-lead operations, sync.<br>• Calls: Aircall, **call mode**, recording, consent, transcription.<br>• Email: shared and personal sync, threads, send.<br>• Notification centre, push, Chat, reminders | **M3:** all 5 webhooks and both Gmail syncs on new modules; SDR day fully on the new UI | 16–20 ew |
| **4. Meetings, intelligence, marketing** (6–7 wks) | • Meetings + Calendar; tl;dv/Fireflies notes; pre-meeting briefs.<br>• **AI tasks:** the system generators come back behind `ENABLE_SYSTEM_TASKS`, off by default as today.<br>• Zippy: record-aware, with a regression suite.<br>• Knowledge on pgvector.<br>• RB2B, RecoTap, enrichment.<br>• Marketing inbound, funnel and MQL | **M4:** no legacy AI, meeting or marketing code left | 11–13 ew |
| **5. Reporting, admin, long tail** (6–7 wks) | • Metrics layer; Sales Analytics with drill-down.<br>• Weekly digest, US/ROW pod reports and team activity report with **2 weeks of golden-master parity**.<br>• Settings, team, roles, Integrations page; import wizard.<br>• Sales library (battlecards, resources, Data Room) and custom demos. Angel-investor mapping and the execution tracker are dropped (owner, 2026-10-27).<br>• UI that's dormant behind `SHOW_*` flags | **M5:** report parity signed off by the owner; every FEATURES.md item checked | 12–15 ew |
| **6. Decommission** (2–3 wks) | Delete legacy code; final contract window (`timestamptz`, dropped columns); retire Celery and beat; docs | **M6:** legacy LOC = 0 | 3–5 ew |
| **Total** | | | **~77–97 ew**: about 9–11 months with 2 engineers, 6–8 with 3. Tier-1 new features (§6.3) add 17–22 ew |

**Sequencing.**
- **Core records come first** because every other module links to them.
- **Engagement comes before reports** because reports read what engagement writes.
- **Reports come last** because they need the final activity model, and parity can be proven only once the inputs are stable.

Value lands at every milestone from M1 (around week 9). Phases 3 and 4 can overlap with a third engineer.

---

## 9. Risks

| Risk | Likelihood / impact | Mitigation |
|---|---|---|
| A feature is missed or quietly dropped | Medium / High | FEATURES.md is the contract. Pilot sign-off per item. The inventory is regenerated before phase 1. Legacy code is deleted only after every item is checked |
| The redesign slows reps down at first, against their muscle memory | High / Medium | • Pilot with power users; keyboard shortcuts.<br>• A "what changed" note and a 5-minute video per module.<br>• The legacy route stays reachable behind a flag for 1–2 weeks after go-live.<br>• Task times measured against the baseline.<br>• Optional DAP tours (N15) |
| Design churn delays modules | Medium / Medium | Kit and templates first; wireframe reviews time-boxed to one round; design decisions logged |
| New features creep into the parity work | High / Medium | Parity first. Every §6.3 item needs the owner's go-ahead and has its own estimate |
| The strangler never finishes, leaving two codebases | Medium / High | No new features in legacy; legacy LOC tracked weekly; per-module deletion is part of "done"; dated milestones |
| Two writers on one table during the transition | Medium / High | Single-writer rule with delegation. DB constraints and triggers catch the rest, and the audit log shows who wrote what |
| Report numbers move and people lose trust | High / Medium | Golden-master parity for 2 weeks. Every intended definition change documented and approved before the switch |
| An event is missed or doubled when an integration switches | Medium / High | Inbox with unique keys, overlap windows, replay tooling, one owner per job |
| A data-migration bug | Medium / High | Prod-snapshot rehearsal, reconciliation reports, fresh backups and PITR. Contract only after 2 stable weeks |
| PII exposure in the rehearsal environment | Low / High | Isolated namespace, named access, outbound gate set to deny-all, auto-delete after each rehearsal, owner approval |
| Unpatched in-cluster Postgres (`bitnamilegacy`) | Already present / High | Move it in phase 0, before any data migration |
| Team bandwidth (demos and Studio work compete) | High / High | An explicit staffing decision. Phases sized so each ends in a usable milestone |
| OAuth tokens invalidated during the switch | Low / High | Keep the same Google OAuth client and callback URLs. Move tokens; never re-mint them |
| Prod deployed from a laptop again with stale values | Medium / High | CI-only builds and deploys; sops-encrypted values in git |
| Someone "fixes" open access during the rewrite | Medium / Medium | `access_policy` tests pin the owner's decisions |
| A Claude model ID is retired | Medium / Low | Model IDs in config, one gateway, a smoke test per feature |

---

## 10. Open questions for the owner

1. **Strategy.** Approve the strangler on the same database (recommended) over a big-bang rewrite? Or run a 1–2 week Twenty spike first (§3)?
2. **Staffing and policy.** Who works on this, at what allocation? Do you accept "legacy gets fixes only; new features only in the new code" from phase 1?
3. **Postgres hosting.** Which of these?
   - Azure Database for PostgreSQL Flexible Server (recommended: PITR, patching, HA).
   - CloudNativePG in AKS.
   - Stay in-cluster on maintained images.

   Today's `bitnamilegacy` images get no updates.
4. **Rehearsals on real data.** May we restore prod dumps into a locked-down `gtm-rehearsal` namespace? Who may access it?
5. **Feature inventory.** Please skim [FEATURES.md](FEATURES.md) and add anything missing, especially things people rely on outside the UI: exports they reuse, emails they expect, scripts.
6. **Gateway.** Who owns the gateway in front of `gtm.beacon.li`? It isn't in our charts. The plan avoids changing it, but cookie sessions and CSP need its headers checked.
7. **Job runner.** Procrastinate, with Celery as the fallback (§5). Confirm?
8. **Vector store.** OK to move knowledge search from Qdrant to pgvector?
9. **Design help.** Can a product designer join part-time for phases 1–2? Or should engineers work from the kit and templates alone?
10. **Custom fields.** Does sales ops need to add fields without a deploy (N9), or are typed columns enough?
11. **Sessions on mobile.** Cookie sessions must work in the installed iOS/Android home-screen app. OK to require one re-login at the switch?
12. **`companies.opp_*` fields.** They're kept under the parity rule. Should they move onto deals, or stay on the account?
13. **Report definitions.** For metrics whose legacy definition is known to be wrong: ship the corrected numbers with a changelog, or reproduce the legacy numbers exactly until you sign off?
14. **LLM providers.** The code uses Anthropic for Zippy, AI tasks and briefs, and OpenAI for embeddings and Whisper. Keep that split?
15. **AI tasks.** The system-task generators come back behind the same switch, which is off in prod today. Which of them do you want switched **on** after the rewrite?
16. **Observability backend.** Does the AKS cluster already run Prometheus and Grafana (or Azure Managed Prometheus)? Or should the CRM bring the OTel Collector, Tempo and Prometheus shape from Bao's `infra/monitoring`?
17. **New features.** Which Tier-1 items (N1–N8) should be scheduled, and should marketing's lead intake (N1) come first?
18. **Deal dates.** `close_date_est` is labelled "Date of meeting", but filters and analytics treat it as the close date; `close_date` is a separate field. Which is which in the rebuilt deal page?
