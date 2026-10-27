# Open-source CRM research for the GTM-tool rewrite: Twenty, Atomic CRM, Frappe CRM

> **Input to [PLAN.md](../PLAN.md).** Where a "for the CRM" suggestion here differs from the plan, the plan decides. For example, this note may suggest keeping Celery; the plan recommends Procrastinate, with Celery as the fallback.

Research date: 2026-10-26. Evidence: official docs and release notes (fetched live), GitHub API metadata, and read-only shallow clones of each default branch (nothing installed or executed). File links are pinned to the commit read.
Beacon lens: FastAPI/SQLModel/Celery/Postgres/Qdrant, React front end, about 23 users, open access inside the team, a dozen-plus vendor integrations. Effort figures are rough, unvalidated estimates.

## TL;DR

- None of the three is a drop-in platform for Beacon. Twenty is the only credible "buy" candidate (Gmail/Calendar sync, workflow builder, API, apps SDK) but forces a TypeScript/NestJS operating model. Atomic CRM is a UI/SQL template with almost no backend features. Frappe CRM brings MariaDB, Frappe conventions and a Vue UI.
- Best ideas to borrow: Twenty's mailbox sync design and event-driven timeline, Frappe's automation safeguards and "config as data" enrichment, Atomic's Postgres-native search and list views.
- Custom fields come in three flavours: runtime DDL driven by metadata (Twenty), hand-edited SQL plus code (Atomic), DocType metadata with ALTER TABLE (Frappe). For one internal tenant, fixed tables plus a small JSONB registry is the cheaper choice.
- Open access: Atomic already behaves that way; Frappe defaults to owner-only visibility (give everyone the Sales Manager role); Twenty's row-level rules are a paid feature Beacon does not need.
- Licenses: Twenty is AGPL plus commercial Enterprise files (audit logs, SSO, row-level, record sharing); Frappe CRM is AGPL; Atomic is MIT.

## 1. Comparison table

| | Twenty | Atomic CRM | Frappe CRM |
|---|---|---|---|
| Version read | `main` @ [34836a1](https://github.com/twentyhq/twenty/tree/34836a1) (2026-10-26); release [twenty/v2.51.0](https://github.com/twentyhq/twenty/releases/tag/twenty/v2.51.0) (2026-10-25) | `main` @ [ac0e5c7](https://github.com/marmelab/atomic-crm/tree/ac0e5c7) (2026-10-26); release [v1.6.0](https://github.com/marmelab/atomic-crm/releases/tag/v1.6.0) (2026-09-22) | `develop` @ [f0266c3](https://github.com/frappe/crm/tree/f0266c3) (2026-10-26); release [v1.89.1](https://github.com/frappe/crm/releases/tag/v1.89.1) (2026-10-23, cut from `main`) |
| Maturity | ~59.8k stars, ~9.8k forks, ~780 contributors, ~3.5k commits in 90 days, release every 1-4 days, created Dec 2022 | ~1.4k stars, ~900 forks, ~25 contributors (mostly Marmelab), ~200 commits in 90 days, 3 tagged releases so `main` runs ahead, created May 2024 | ~3.9k stars, ~1.5k forks, ~86 contributors (Frappe staff plus bots), ~1.8k commits in 90 days, about weekly releases, created Jul 2023 |
| Stack | TypeScript Nx monorepo: NestJS 11, TypeORM, graphql-yoga, BullMQ, Postgres 16, Redis (optional ClickHouse, S3, Lambda); React 19, Jotai, Apollo 4, Linaria, Lingui | React 19 + Vite SPA on shadcn-admin-kit/ra-core, TanStack Query, Tailwind 4; backend is only Supabase (Postgres, PostgREST, Auth, Storage, Deno edge functions) | Python on Frappe Framework (v15/v16 for `main`, v17 for `develop`; framework MIT), MariaDB, Redis (RQ, socket.io); Vue 3, Pinia, frappe-ui SPA |
| License | AGPL-3.0 plus an Application Exception for apps using the public APIs; ~500 server files marked Enterprise are commercial; SDK, CLI, UI kit, shared package, bundled apps are MIT | MIT | AGPL-3.0 (framework MIT) |
| Deploy | Docker Compose (server, worker, Postgres 16, Redis; 2 GB RAM minimum), Helm chart and k8s/terraform in repo, upgrade migrations run at boot | Static SPA on a CDN plus a Supabase project (docs cover supabase.com and local Docker); `make` targets push migrations and functions; Postmark for inbound mail | bench processes (web, socket.io, scheduler, RQ workers) with MariaDB and Redis; Frappe Cloud, Docker/easy-install, Helm chart repo (frappe/helm) |
| Custom fields/objects | Metadata tables in a core schema plus a Postgres schema per workspace; runtime migration runner issues real DDL; a new object gets UI, REST, GraphQL, workflows at once | Nothing at runtime: add a column via declarative SQL and migration, then edit view, types and forms by hand (fork model); stages/categories in one JSONB config row | DocType metadata in DB; Custom Field and Property Setter rows add real columns by ALTER TABLE from the Customize Form UI; child tables, Link, Dynamic Link |
| Permissions | Roles with object, field, settings and action rights, role-bound API keys; row-level rules and SSO are premium | Row-level security lets every signed-in user do everything; admin flag only for settings and user admin | Roles, DocPerm, field permlevels, User Permissions, sharing; CRM adds a sales hierarchy (Sales Users see only own or assigned leads/deals) |
| Automation | Visual workflows (record-event, manual, cron, webhook triggers; CRUD, email, HTTP, code, branch, loop, delay, form, AI, wait), versions, BullMQ runs; TypeScript logic functions | None: DB triggers and `pg_net` calls to edge functions; no scheduler, queue or retries | Automation Flow engine (framework beta) with CRM events/actions, RQ jobs, `scheduler_events` cron, assignment rules, Webhook doctype |
| Email/calendar sync | Native per-user Gmail (history cursor, optional Pub/Sub push), Microsoft Graph, IMAP/SMTP; Google/Microsoft/CalDAV calendars; Message-ID dedupe; participants matched to Person | No mailbox or calendar sync; BCC/forward to a Postmark address creates notes on contacts | Framework Email Account over IMAP/SMTP into Communication linked to Lead/Deal; Google Calendar via framework per-user sync, not CRM-aware |
| Search | Postgres tsvector per object (simple + unaccent) with ILIKE fallback | Generated tsvector columns, GIN indexes, `global_search()` SQL function, prefix match | Command palette LIKE queries on a few fields; no full-text for CRM data |
| API | REST + GraphQL generated per workspace, metadata API, role-bound API keys, OAuth, HMAC webhooks, MCP; 100 req/min, 60-record batches | PostgREST + OpenAPI, Supabase JWT/keys, no outbound webhooks, MCP edge function | `/api/resource` + whitelisted `/api/method`, token key:secret, OAuth, HMAC-signed Webhook doctype |
| Tests/CI | Server: ~1.7k unit spec files, ~900 DB/Redis integration specs; 9 Playwright specs; Storybook; ~59 workflow files incl. cross-version upgrade | Vitest in a real browser plus edge-function tests (38 test files), 6 Playwright specs, Storybook, 3 workflow files | Python tests (67 files, MariaDB), Vitest (41 files), 6 Playwright specs, migrate-from-base job, Codecov |
| Adopt as platform | Conditional, unlikely | No | No |

## 2. Per-CRM findings

### 2.1 Twenty (twentyhq/twenty)

**Basics**
- Open CRM pitched as AI-ready and extensible (apps SDK, MCP, workflows). Needs Postgres 15+; Azure Managed Redis has a documented cache-prefix workaround.
- Pace: each of v2.48 to v2.51 (16-25 Oct 2026) carries a breaking-change note, e.g. a mandatory rich-text data migration (BlockNote to TipTap), IMAP/SMTP certificate checks on by default and server-enforced app permissions. Cross-version upgrades work since v1.23; upgrade commands run at boot.
- Free self-hosting includes email/calendar sync and workflows; SSO, row-level permissions and audit logs need the paid Organization plan.
- Sources: [releases](https://github.com/twentyhq/twenty/releases), [LICENSE](https://github.com/twentyhq/twenty/blob/34836a1/LICENSE), [pricing plans](https://docs.twenty.com/user-guide/billing/capabilities/pricing-plans), [upgrade guide](https://docs.twenty.com/developers/self-host/capabilities/upgrade-guide), [self-host setup](https://docs.twenty.com/developers/self-host/capabilities/setup).

**Data model**
- About 40 standard objects. Core: Company, Person, Opportunity (amount, close date, stage, probability, point of contact, owner), Task, Note, Attachment, CalendarEvent, Message and MessageThread, CallRecording, Dashboard, Workflow/Run/Version.
- Notes and tasks attach to any record through target junction objects holding one nullable FK per target type (typed, unlike a type+id pair).
- Storage is metadata plus real columns, no EAV. `objectMetadata`, `fieldMetadata`, `role`, `objectPermission`, `webhook` and others sit in a core schema; record tables live in a per-workspace schema named from the workspace id.
- Metadata edits become workspace-migration actions applied by a runner. It maps field types to text, uuid, numeric, float, boolean, timestamptz, date, enum, jsonb or tsvector, flattens composite fields (name, emails, phones, links, address, currency, actor) into prefixed columns, and can defer, retry and cron-recover heavy actions.
- Every record has id, timestamps, actor, position and soft delete.
- Timeline: a queue job turns internal object events into `timelineActivity` rows routed to every related record by registered activity types; a field can opt out (`isAuditLogged`) and restricted fields are omitted.
- Audit: a separate event-log pipeline writes to ClickHouse and only activates when a ClickHouse URL is configured; the Audit logs entitlement is premium (the app-monitoring doc keeps 90 days and shows only 2 hours without it).
- Sources: [column mapping](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/engine/workspace-manager/workspace-migration/workspace-migration-runner/utils/field-metadata-type-to-column-type.util.ts), [schema name](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/engine/workspace-datasource/utils/get-workspace-schema-name.util.ts), [timeline job](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/modules/timeline/jobs/upsert-timeline-activity-from-internal-event.job.ts), [event sinks](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/engine/core-modules/event-logs/ingest/event-sink-availability.ts), [data model doc](https://docs.twenty.com/getting-started/core-concepts/data-model).

**Permissions**
- Roles carry default object rights (see, edit, soft-delete, destroy) with per-object overrides and per-field rights (see, edit, none), plus workspace-setting and action flags (import, export, send email, API keys, workflows). API keys can be bound to a role.
- Row-level predicates, SSO and record sharing code carry the Enterprise license marker. No first-class teams.
- Sources: [permissions guide](https://docs.twenty.com/user-guide/permissions-access/capabilities/permissions), [API doc](https://docs.twenty.com/developers/extend/api).

**Workflows, scheduling, webhooks, job engine**
- Triggers: record event (created, updated, deleted, upserted), manual (single, bulk, global), cron (presets or custom pattern), webhook.
- Steps: record CRUD/find/upsert, send or draft email, create calendar event, HTTP request, code, if/else, filter, iterator, delay, wait-for-event, form, AI agent, classify. Versions are draft, active, deactivated or archived; runs show per-step output and a waiting state.
- BullMQ on Redis with 28 named queues (messaging, calendar, workflow, webhook, cron, email, contact-creation, entity-events-to-db, event-log and more) and a separate worker process. Recurring jobs are registered by `cron:*` CLI commands that the docs tell you to run after install.
- Apps add TypeScript logic functions triggered by HTTP route, cron, DB event, AI tool or workflow step. The execution driver is disabled by default in production; the options are local (no sandbox, trusted code only) or AWS Lambda.
- Outbound webhooks fire on record created, updated or deleted with an HMAC header; non-2xx replies are logged as failures, retries are not documented.
- Sources: [trigger types](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/modules/workflow/workflow-trigger/types/workflow-trigger.type.ts), [queues](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/engine/core-modules/message-queue/message-queue.constants.ts), [workflows doc](https://docs.twenty.com/getting-started/core-concepts/workflows), [logic functions](https://docs.twenty.com/developers/extend/apps/logic/logic-functions), [webhooks](https://docs.twenty.com/developers/extend/webhooks).

**Email, calendar, other integrations, API**
- A per-user OAuth connected account becomes a message channel with an explicit sync-stage state machine (list fetch pending/scheduled/ongoing, import pending/scheduled/ongoing, failed) advanced by crons, plus watchdogs for stale-ongoing and failed channels.
- Gmail uses the history cursor; an optional Pub/Sub watch pings a webhook; Google Calendar watches are replaced rather than extended. Settings cover folder policy, group and non-work email exclusion, internal mail (off by default) and a contact auto-creation policy (none, sent, sent and received) that creates Person and Company (company from the email domain).
- Dedupe: messages are keyed by the RFC Message-ID header; one Message can have associations in several channels (provider message id, thread id); saves run in one transaction. Participants keep a handle and are matched to Person by canonicalised primary or additional emails and to workspace members, with re-matching when a person's email changes.
- Calendar: Google, Microsoft and CalDAV drivers store the provider event id and iCalUID. Shared inbox: forward to an SES or Resend inbound webhook, or connect a mailbox.
- Other: Zapier package, MCP server, built-in email campaigns, apps for Fireflies, Fathom, Granola, a call recorder, Slack, Teams, Discord, Linear. The Fireflies app upserts a CallRecording (transcript, summary) under a deterministic id and links it to the CalendarEvent by provider id or iCalUID, with backfill and daily-healer functions.
- API: REST and GraphQL for data plus a metadata API, generated from the workspace schema; 100 requests/min and 60-record batches by default.
- Sources: [Gmail history](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/modules/messaging/message-import-manager/drivers/gmail/services/gmail-get-history.service.ts), [message dedupe](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/modules/messaging/message-import-manager/services/messaging-message.service.ts), [contact creation](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/modules/messaging/message-import-manager/services/messaging-save-messages-and-enqueue-contact-creation.service.ts), [participant matching](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/modules/match-participant/match-participant.service.ts), [Google watch](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/modules/connected-account/webhook-subscription-manager/drivers/google/google-webhook-subscription.driver.ts), [sync stages](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-shared/src/types/MessageChannelSyncStage.ts), [Fireflies app](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-apps/public/fireflies/README.md), [email channels doc](https://docs.twenty.com/user-guide/calendar-emails/capabilities/email-channels).

**Search, import/export, audit**
- Search: each object has a tsvector column built from configured search fields (simple config, unaccent), ranked with ts_rank, with an ILIKE fallback guarded by a timeout. No external engine.
- Import: CSV/XLSX in the UI, 10k rows per file, field mapping, relation import. Uniqueness keys decide insert versus update (default Person email, Company domain, optional custom unique fields; a soft-deleted match is restored); duplicates inside the file are highlighted.
- Export: CSV of the current view (docs cap it at 20k rows; since v2.51 only exports of 200 records or fewer download directly, larger ones appear to run as a background job).
- Record history is the timeline above; the real audit log is the premium ClickHouse feature.
- Sources: [search service](https://github.com/twentyhq/twenty/blob/34836a1/packages/twenty-server/src/engine/core-modules/search/services/search.service.ts), [uniqueness rules](https://docs.twenty.com/user-guide/data-migration/capabilities/uniqueness-constraints), [file limits](https://docs.twenty.com/user-guide/data-migration/capabilities/file-formats).

**Code organisation and testing**
- Server `src/engine` is the platform (GraphQL/REST/MCP api, ~85 core modules, ~90 metadata modules of which 37 are `flat-*` cache shapes, twenty-orm, workspace-manager with migration builder and runner). `src/modules` is the CRM domain (company, person, opportunity, task, note, messaging, calendar, match-participant, contact-creation-manager, timeline, workflow, call-recording). Plus `queue-worker` and `database` (core and ClickHouse migrations). Roughly 13k server and 11.7k front files.
- Front: feature modules (object-metadata, object-record with ~530 field-renderer files, views, page-layout, workflow, command-menu, settings, spreadsheet-import). Custom objects reach the UI because the front loads object, field and view metadata into a store (refreshed over SSE) and renders generic table, board, calendar and record pages by field type; apps add front components.
- Tests are in the table; CI also checks breaking changes and cross-version upgrades.

**Borrow / avoid.** Borrow the sync-stage machine with watchdogs, Message-ID dedupe with per-channel associations, participant matching with re-match, events-to-timeline projection, deterministic vendor upserts with backfill/healer, HMAC webhooks and an SSRF allow-list. Avoid runtime DDL plus schema-per-tenant (large, needless for one tenant), manual cron registration, premium-gated audit, and the unsandboxed local function runtime.

**Adopt-as-platform check.** Conditional, unlikely. Carries over natively: Google sign-in, Gmail/Calendar sync, workflows, API, MCP, a Fireflies app. Blockers: extensions must be TypeScript and sandboxed execution needs AWS Lambda (Beacon runs on Azure) or the unsandboxed local driver, so Python integrations would stay as sidecars calling its API; audit logs, SSO, row-level and record sharing are commercial and server changes fall under AGPL; different object model means migrating 61k activities and 7.5k recordings; four consecutive releases with breaking notes. Rough effort: 4-7 person-months (about 8 custom integrations at 1-3 weeks each, plus 3-4 weeks migration and 3-4 weeks UI/workflow rework) and about 0.2 FTE ongoing upgrade tax.

### 2.2 Atomic CRM (marmelab/atomic-crm)

**Basics**
- A small, fork-and-own CRM template (about 15k lines of CRM code) from Marmelab, MIT. Upstream changes arrive by re-pulling components from a shadcn registry into your fork, not by upgrading a dependency.
- v1.6.0 (2026-09-22) added i18n, declarative schemas, CSV import, bulk tagging and an MCP task-list app; `main` already carries later work (global search, deal categories). Ships an agent harness for AI-assisted changes.
- Sources: [README](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/README.md), [AGENTS.md](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/AGENTS.md), [CHANGELOG](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/CHANGELOG.md), [architecture doc](https://marmelab.com/atomic-crm/doc/developers/architecture-choices/), [updates doc](https://marmelab.com/atomic-crm/doc/developers/getting-updates/).

**Data model**
- Tables: companies, contacts, contact_notes, deals, deal_notes, tasks, tags, sales (users, with an administrator flag), a singleton configuration row, an excluded-favicon-domains list.
- Relations lean on Postgres arrays: deals hold `contact_ids`, contacts hold `tags`; emails and phones are JSONB lists; note attachments are JSONB arrays plus a storage bucket. Tasks must belong to a contact. Views (`contacts_summary`, `companies_summary`) feed list pages.
- Custom fields: add a column in SQL, generate a migration, rebuild the summary view, then edit TS types, forms, sidebar, import and export code. No custom objects.
- Timeline and audit: the `activity_log` view unions "created" rows (company, contact, note, deal, deal note). No change history, no audit table.
- Sources: [tables](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/supabase/schemas/01_tables.sql), [views](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/supabase/schemas/03_views.sql), [custom fields doc](https://marmelab.com/atomic-crm/doc/developers/custom-fields/).

**Permissions.** Row-level security is on for every table, but policies let any authenticated user read, insert, update and delete everything; only configuration writes and user management check the admin flag, and users are disabled, never deleted. This is exactly the owner's open-access model, with no teams, roles or field rules. Source: [policies](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/supabase/schemas/05_policies.sql).

**Workflows and automation.** None. Side effects are database triggers (default owner, lowercase emails, attachment cleanup via `pg_net` HTTP calls to an edge function). No scheduler, job queue, retry or outbound webhook. Source: [architecture doc](https://marmelab.com/atomic-crm/doc/developers/architecture-choices/).

**Email, calendar, other integrations, API**
- Inbound email only: Postmark receives mail BCC'd or forwarded to a CRM address and posts to an edge function that identifies the rep by sender, finds or creates the contact (and a company from the domain, skipping free-mail providers), parses forwarded originals and adds a note. Partial failures answer 403 so Postmark does not redeliver. No Gmail or Calendar API sync and no Message-ID dedupe.
- Auth: Google, Azure, Keycloak, Auth0 and SAML through Supabase Auth.
- API: PostgREST with OpenAPI, Supabase keys plus user JWT. An MCP server (edge function with Supabase OAuth) exposes a read-only SQL tool, a validated write tool and a task-list UI.
- Sources: [Postmark handler](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/supabase/functions/postmark/index.ts), [inbound email doc](https://marmelab.com/atomic-crm/doc/developers/inbound-email-configuration/), [API doc](https://marmelab.com/atomic-crm/doc/developers/atomic-crm-api/), [MCP function](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/supabase/functions/mcp/index.ts), [MCP doc](https://marmelab.com/atomic-crm/doc/users/mcp-server/).

**Search, import/export, audit**
- Search: each searchable table has a generated tsvector (unaccented, split on non-alphanumerics) with a GIN index (partial for open tasks and live deals). `global_search()` runs under the caller's security, needs every word to match as a prefix, caps each resource and returns 50 hits by recency.
- Import: CSV for contacts, companies and deals runs in the browser in the background with a progress bar; companies and tags are matched or created by name; unknown columns are ignored; a whole-CRM JSON import exists. Export: CSV and vCard. Contact merge is an edge function; there is no dedupe beyond manual merge.
- Sources: [search SQL](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/supabase/schemas/08_search.sql), [global search doc](https://marmelab.com/atomic-crm/doc/users/global-search/), [import doc](https://marmelab.com/atomic-crm/doc/users/import-data/), [merge doc](https://marmelab.com/atomic-crm/doc/users/merging-contacts/).

**Code organisation and testing**
- `supabase/` holds declarative schema files (source of truth), generated migrations and six edge functions. `src/components/atomic-crm` is organised per entity (contacts, companies, deals, tasks, notes, activity, dashboard, settings, providers); `admin` and `ui` folders are vendored on purpose. A data-provider seam allows an in-browser FakeRest backend for demos and tests.
- Tests: Vitest in browser mode, Playwright e2e, Storybook; CI runs lint, typecheck, tests, e2e and build.
- Sources: [vitest config](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/vitest.config.ts), [CI](https://github.com/marmelab/atomic-crm/blob/ac0e5c7/.github/workflows/check.yml), [data providers doc](https://marmelab.com/atomic-crm/doc/developers/data-providers/).

**Borrow / avoid.** Borrow Postgres-native search, views for list endpoints, declarative schema, BCC/forward capture as a fallback path, singleton JSONB settings for vocabularies, and the read-only-SQL guard for an MCP server. Avoid business logic in the browser, arrays instead of join tables, trigger-driven HTTP side effects, and having no audit trail.

**Adopt-as-platform check.** No. It matches Beacon's React/TypeScript front end and open-access rule, but has no Gmail/Calendar sync, workflows, job queue, audit, outbound webhooks or call/meeting objects, and tasks attach only to contacts. It needs Supabase (my inference: heavy to self-host on AKS, otherwise a SaaS dependency) and Deno functions beside Beacon's Python/Celery code. Every integration would be custom and Gmail/Calendar sync, workflows and audit would be built from scratch, so effort is 6-9 person-months, effectively a rewrite on a smaller base; use it as a UI/SQL reference only.

### 2.3 Frappe CRM (frappe/crm)

**Basics**
- Frappe Technologies' CRM, an app on the Frappe Framework (framework v16.53.0 on 2026-10-22). `main` is the stable v1.x line for Frappe v15/v16; `develop` is the unstable line for v17 (the one read; `main` has the same automation, permission, enrichment and lead-sync code). WhatsApp is a separate app that `develop` requires.
- Deploy: Frappe Cloud, Docker/easy-install, or bench. Framework Postgres support is described by maintainers and users as beta or experimental, and the CRM CI runs MariaDB only.
- Sources: [README](https://github.com/frappe/crm/blob/f0266c3/README.md), [hooks.py](https://github.com/frappe/crm/blob/f0266c3/crm/hooks.py), [pyproject](https://github.com/frappe/crm/blob/f0266c3/pyproject.toml), Postgres threads [1](https://discuss.frappe.io/t/status-of-compatibility-with-postgres/161316) and [2](https://discuss.frappe.io/t/postgresql-support-in-next-version-of-frappe-framework/160668).

**Data model**
- Doctypes: CRM Lead (prospect, ~47 fields), CRM Deal (~52 fields; organization link, contacts child table with a primary flag, source lead), CRM Organization (named by company name), framework Contact, CRM Task and FCRM Note (attached to a lead or deal through a Dynamic Link pair), CRM Call Log, CRM Status Change Log (child table), status doctypes, SLA, territory, products.
- Convert-to-deal creates deal, contact and organization and has a return-existing flag for safe retries.
- Storage: each DocType is a table with a `tab` prefix; Customize Form adds Custom Field rows that become real columns; deleted fields keep their columns until trimmed and tables have row-width limits. CRM field layouts and form scripts (evaluated in the browser) are stored as records.
- Timeline: `get_activities` merges Version diffs (change tracking is on for lead, deal and note), emails, comments, calls, notes, tasks, attachments and status changes. Dynamic Link is flexible but gives no foreign-key integrity.
- Sources: [lead doctype](https://github.com/frappe/crm/blob/f0266c3/crm/fcrm/doctype/crm_lead/crm_lead.json), [activities](https://github.com/frappe/crm/blob/f0266c3/crm/api/activities.py), [CRM skill file](https://github.com/frappe/crm/blob/f0266c3/skills/frappe-crm/SKILL.md), [DocTypes doc](https://docs.frappe.io/framework/user/en/basics/doctypes), [field limits](https://docs.frappe.io/erpnext/maximum-number-of-fields-in-a-form).

**Permissions**
- Framework layers: roles and DocPerm rows, permission levels for field-level rights, User Permissions for record-level limits, sharing, owner-only rules. CRM has Territory records and extends assignment rules for ownership routing; there is no Team object.
- CRM adds query-condition hooks: Sales Users always see only leads and deals they own or are assigned (even with the hierarchy off); Sales Managers see everything unless placed in the Sales Hierarchy tree (nested set), which limits them to their subtree. Open access therefore means giving every user the Sales Manager role.
- Sources: [org_hierarchy.py](https://github.com/frappe/crm/blob/f0266c3/crm/permissions/org_hierarchy.py), [hierarchy doc](https://github.com/frappe/crm/blob/f0266c3/docs/user-hierarchy.md), [framework permissions doc](https://docs.frappe.io/framework/user/en/basics/users-and-permissions).

**Workflows, scheduling, webhooks, job engine**
- Automation Flow (framework, beta, page updated 2026-09-30): triggers on document events, dates, schedules, app events or manual runs; steps update fields, notify, assign, call webhooks, wait and branch. Matching triggers are queued after commit, repeated saves merge into one run, runs log per-step output and are purged after 30 days.
- Safeguards: site kill switch, recursion depth limit (3), auto-disable after repeated failures (10). Only System Managers edit flows; test runs roll back and skip webhooks.
- CRM adds events (prospect emailed, prospect replied, lead qualified or converted, deal stage changed, won, lost, task overdue) with correlation keys for thread-level and record-level waits, actions (adjust lead score, set temperature, convert lead, send email, notify) and ten installable reference flows.
- Job engine: RQ queues short, default, long (docs: 300/300/1500 s timeouts) and `scheduler_events` (all, hourly, daily, cron strings). Lead-sync sources poll every 5/10/15 minutes, hourly, daily or monthly.
- Webhook doctype: per-doctype event, condition, Jinja body, HMAC-SHA256 signature; retries are not documented.
- Sources: [hooks.py](https://github.com/frappe/crm/blob/f0266c3/crm/hooks.py), [events.py](https://github.com/frappe/crm/blob/f0266c3/crm/automation/events.py), [framework Automation Flow](https://docs.frappe.io/framework/automations), [CRM automations](https://docs.frappe.io/crm/automations/introduction), [background jobs](https://docs.frappe.io/framework/user/en/api/background_jobs), [webhooks](https://docs.frappe.io/framework/user/en/guides/integration/webhooks).

**Email, calendar, other integrations, API**
- Email: the CRM UI creates a framework Email Account (Gmail, Outlook and others over IMAP/SMTP with a password; initial sync of 100; INBOX appended to CRM Lead). Incoming mail becomes a Communication linked to a Lead or Deal and can auto-create a lead (skipped if a lead with that email exists or the sender looks automated). No Gmail API cursor, and cross-mailbox dedupe (shared plus personal) is not documented.
- Calendar: framework Google Calendar sync is per user, covers public or owned Events, pushes create/edit/delete to Google and pulls new or updated events (Google-side deletions are not documented), and misses single cancelled occurrences of recurring events. It is not tied to CRM records.
- Telephony: Twilio and Exotel with call logs, recordings and number matching (uses the `phonenumbers` library); WhatsApp app; Meta lead-form sync with a failed-sync log; ERPNext mirror; a website-crawl enrichment engine whose rules and field mappings are doctypes and whose runs keep per-value provenance.
- API: `/api/resource` CRUD, `/api/method` whitelisted Python, token or OAuth auth, expand/filters/pagination; no rate-limit docs.
- Sources: [email account API](https://github.com/frappe/crm/blob/f0266c3/crm/api/settings.py), [incoming email handling](https://github.com/frappe/crm/blob/f0266c3/crm/utils/__init__.py), [lead sync](https://github.com/frappe/crm/blob/f0266c3/crm/lead_syncing/background_sync.py), [enrichment README](https://github.com/frappe/crm/blob/f0266c3/crm/domain_enrichment/README.md), [Google Calendar doc](https://docs.frappe.io/framework/user/en/guides/integration/google_calendar), [REST doc](https://docs.frappe.io/framework/user/en/api/rest).

**Search, import/export, audit**
- Search: permission-filtered LIKE across a few fields (command palette). Leads and deals are not set up for the framework's global search.
- Import/export: framework Data Import (CSV/XLSX or a public Google Sheet, template download, column mapping, validation preview, insert or update by ID; the June 2026 release added insert-or-update and value mapping/skip row). No hard row limit, a few thousand at a time is advised. No built-in fuzzy dedupe; organisations are unique by name and email-created leads check for an existing email.
- Audit: Version history plus the status-change child table. Scheduled reports come from the framework Auto Email Report (daily/weekly, HTML/XLSX/CSV).
- Sources: [command palette](https://github.com/frappe/crm/blob/f0266c3/crm/api/command_palette.py), [Data Import doc](https://docs.frappe.io/erpnext/data-import) (updated 2026-04-27), [June 2026 product update](https://frappe.io/blog/product-updates/product-updates-for-june-2026), [Auto Email Report doc](https://docs.frappe.io/erpnext/auto-email-reports).

**Code organisation and testing**
- Python app `crm/`: `fcrm/doctype/*` (~35 doctypes), `api/`, `automation/`, `permissions/`, `integrations/` (Twilio, Exotel, ERPNext), `lead_syncing/`, `domain_enrichment/`, `patches/`, `overrides/`. Frontend `frontend/src` (pages, components, stores, form-script runtime) is built with Vite into the app.
- The frontend reads DocType meta at runtime, so custom fields can be surfaced through layout and column settings without frontend code.
- Tests: Frappe test runner on MariaDB 10.6 with Redis, Vitest, Playwright, a migrate-from-base-branch job, Codecov.
- Sources: [server-tests workflow](https://github.com/frappe/crm/blob/f0266c3/.github/workflows/server-tests.yml), [AGENTS.md](https://github.com/frappe/crm/blob/f0266c3/AGENTS.md).

**Borrow / avoid.** Borrow the automation safeguards, correlation-keyed waits, "config is data, engine is code" enrichment with provenance, phone-number matching, a dead-letter log for sync sources and idempotent lead conversion. Avoid DocType-everything coupling, browser-evaluated form scripts, Dynamic Link polymorphism, MariaDB-only operations and owner-only default visibility.

**Adopt-as-platform check.** No. Python matches the team, but MariaDB (Postgres is beta) would run beside Beacon's Postgres/Qdrant; Frappe/bench replaces FastAPI, SQLModel, Alembic and Celery; the UI is Vue, not React; Sales User scoping conflicts with open access (workaround: Sales Manager for all); Gmail comes via IMAP rather than the API; AGPL; the automation engine is beta. Built in: Twilio/Exotel telephony (not Aircall), Meta lead sync, Auto Email Report, Data Import. Rough effort: 5-8 person-months (about 9 custom integrations as Python inside a Frappe app, MariaDB operations, Vue UI work and the framework learning curve).

## 3. Borrow / Avoid for Beacon

### 3.1 Borrow (ordered by value)
1. **Channel sync design (Twenty).** One row per connected mailbox or calendar with a sync stage, a provider cursor (Gmail history id), cron-advanced stages, watchdog crons for stuck and failed channels, permission-versus-temporary error classes, and push only as an accelerator. Fits the Gmail shared inbox plus personal sync in Celery.
2. **Message identity (Twenty).** Dedupe on RFC Message-ID with a per-channel association table (provider id, thread id), so the shared inbox and a rep's mailbox yield one message. Store participants with handles and match to prospects by primary plus additional emails, re-matching when emails change.
3. **Timeline as a projection (Twenty).** Emit domain events, build timeline rows asynchronously with routing to the related account, prospect and deal, a registry of activity types and per-field opt-out. Keep a separate change-history table (Frappe Version style, JSON diff per save) for real audit.
4. **Idempotent vendor ingestion (Twenty Fireflies app, Frappe failed-sync log).** Deterministic upsert keys so webhook, summary event and backfill converge on one record; a scheduled healer and bounded backfill; a dead-letter table with retry. Applies to tl;dv, Fireflies, Aircall, Instantly, RB2B and RecoTap.
5. **Automation safeguards (Frappe).** Outbox with per-document dedupe, recursion depth limit, failure threshold that auto-disables, global kill switch, correlation-keyed waits for reply-driven sequences, dry run that rolls back and skips webhooks, run log with per-step output and retention.
6. **Postgres search (Atomic, Twenty).** Generated tsvector columns, partial GIN indexes, prefix tsquery, per-resource caps and SQL views for list pages, plus Twenty's ILIKE fallback with a timeout. Keep Qdrant for Drive semantic search only.
7. **Enrichment as data (Frappe).** Rule and field-mapping tables, provenance on every value and a write policy per field, for RB2B and RecoTap signals.
8. **Phone matching (Frappe).** Normalise numbers with the `phonenumbers` library and keep a digits-only search column to link Aircall calls to prospects.
9. **Webhook hygiene (Twenty, Frappe).** HMAC signatures, SSRF allow-list for outbound HTTP, quick 2xx then queue, per-endpoint rate limit.
10. **Cheap wins.** BCC/forward capture address as a fallback (Atomic), read-only-SQL MCP server for the AI assistant (Atomic), upgrade-status command and secret-rotation docs (Twenty).

### 3.2 Avoid
- **Runtime schema engines** (Twenty metadata plus DDL runner, Frappe DocTypes): large machinery for one tenant. Prefer fixed SQLModel tables plus a small `custom_fields` JSONB with a registry, and promote hot fields to real columns through Alembic.
- **Logic in the browser** (Atomic CSV import and merge) and **eval'd scripts** (Frappe form scripts): keep imports and merges server-side and idempotent.
- **Arrays and Dynamic Links as relations** (Atomic arrays, Frappe Dynamic Link): keep FK tables; Twenty's per-type nullable FK junctions are the better model.
- **DB-trigger HTTP side effects** (Atomic): use an outbox plus Celery. **Manual cron registration** (Twenty): keep schedules in code with locks.
- **Premium-gated essentials** (Twenty audit and row-level): build audit yourself. Per-record visibility (Frappe hierarchy, Twenty row-level) is out of scope given the open-access decision.
- **Fast-moving platform upgrades**: Twenty's last four releases (16-25 Oct 2026) all carry breaking notes; Frappe's automation engine is beta.

### 3.3 How Beacon's objects would map

| Beacon data | Twenty | Atomic CRM | Frappe CRM |
|---|---|---|---|
| Accounts (~1.6k) | Company | companies | CRM Organization |
| Prospects (~7k) | Person | contacts | CRM Lead (pre-qualification) and Contact |
| Deals (~770) | Opportunity | deals | CRM Deal |
| Activities (~61k) | timelineActivity rows plus Message, Note, Task, CalendarEvent | activity_log view plus notes | Version, Communication, Comment, notes, tasks, calls |
| Tasks (~3.8k) | Task plus taskTarget | tasks (contact only) | CRM Task |
| Call recordings (~7.5k) | CallRecording | none | CRM Call Log |
| Meetings (~1.85k) | CalendarEvent | none | framework Event |

Backfilling 61k activities means producing timeline rows or messages in Twenty, notes in Atomic, or Communication/Comment records in Frappe. Whether each API accepts back-dated timestamps and original authors was not tested here and should be checked before any migration estimate is trusted.

### 3.4 Integration coverage if Beacon adopted each (native = ships; app = vendor example exists; custom = Beacon builds it)

| Beacon integration | Twenty | Atomic CRM | Frappe CRM |
|---|---|---|---|
| Gmail shared inbox and personal sync | Native per-user; shared inbox by forwarding or mailbox connect | BCC/forward notes only | IMAP Email Account, no API cursor |
| Google Calendar | Native (also Microsoft, CalDAV) | None | Framework sync, not CRM-aware |
| Instantly campaigns and webhooks | Custom (own campaigns module exists) | Custom | Custom |
| Aircall calls, recordings, transcripts | Custom on CallRecording | Custom | Custom (Twilio and Exotel built in) |
| tl;dv and Fireflies | Fireflies app exists, tl;dv custom | Custom | Custom |
| RB2B and RecoTap | Custom app plus object | Custom | Custom |
| ClickUp import | One-off ETL | One-off ETL | One-off via Data Import |
| Qdrant Drive search | Sidecar plus MCP or front component | Sidecar | Sidecar |
| OpenAI assistant, AI tasks, briefs | Partial (agents, skills, workflows, MCP) | Partial (MCP) | Custom |
| Google Chat and web push | Custom (HTTP step for Chat) | Custom | Custom |
| Scheduled email reports | Workflow cron plus email | Custom | Auto Email Report |

Google sign-in works natively in all three (Twenty and Atomic checked; Frappe social login not checked). In every case Beacon still rebuilds the eight or so vendor integrations and AI features; adoption only saves the generic CRM core, and with Twenty also mailbox and calendar sync and a workflow builder.
Recommendation: keep the rewrite and borrow the patterns above. If leadership wants evidence first, time-box a one-to-two week Twenty spike (import 1k records, sync two mailboxes, port one webhook integration as a Python sidecar) before deciding.
