# Open-source CRM research for the GTM-tool rewrite: EspoCRM, Krayin, Odoo CRM (+ Erxes)

> **Input to [PLAN.md](../PLAN.md).** Where a "for the CRM" suggestion here differs from the plan, the plan decides. For example, this note may suggest keeping Celery; the plan recommends Procrastinate, with Celery as the fallback.

Looked at on 2026-10-26. Context: Beacon GTM-tool (FastAPI/SQLModel/Alembic/Celery/Postgres/Qdrant + React/TS), ~23 users, ~770 deals, 1.6k accounts, 7k prospects, 61k activities, 7.5k call recordings; access stays open inside the team.
Evidence tags: **[src]** read in a shallow clone of the default branch; **[doc]** official docs or release notes; **[2nd]** forum or third-party (weaker); **[est]** my own estimate. Anything unverified is labelled.
Bottom line: none of the three should replace GTM-tool. The integration work is platform-independent and dominates the cost, so use them as pattern libraries (section 7).

| Project | Version looked at | Repo snapshot |
|---|---|---|
| EspoCRM | 10.0.11 (tag 2026-10-23; 10.0.0 was 2026-07-02) | `master` @ c6256d0 |
| Krayin CRM | 2.2.7 (2026-10-16) | `2.2` @ 5eecae0 |
| Odoo Community | 20.0 branch (`release.py` says 20.0 final; 19.0 is the previous stable) | `20.0` @ f03f160 |
| Erxes | 3.4.1 (2026-10-23) | `main` @ 0636b89 |

## 1. Comparison table

| Dimension | EspoCRM | Krayin | Odoo CRM (Community) | Erxes (short) |
|---|---|---|---|---|
| Stack | PHP 8.3-8.5, Slim REST, own ORM + Doctrine DBAL; SPA on a custom Backbone-style framework (partly TS) | PHP 8.3, Laravel 12, Eloquent + repositories, Concord modules; Blade + Vue 3 + Tailwind | Python 3.12-3.14, own ORM, PostgreSQL 16+, WSGI; OWL JS client | Node/TS, Express + Apollo Federation + tRPC, Mongoose; React 18 + Module Federation, Nx |
| License | AGPL-3.0; official add-ons are paid (Advanced Pack, Google Integration) | MIT | LGPL-3.0; Studio, VoIP, marketing automation, appointments, documents, sign are absent from the repo | AGPL-3.0 + no-competing-SaaS clause + separate EE license for some plugins |
| Activity | 3.5k stars, ~70 contributors; 2-3 feature releases/yr, weekly patches | 24k stars, ~67 contributors; 2.2.x patch every 3-6 weeks | 55k stars, ~4.3k contributors; one major per autumn | 4.1k stars, ~260 contributors; 3.4.1 on 2026-10-23 |
| DB / deploy | MySQL 8 / MariaDB 10.6+ / PG 15+; LAMP + cron or daemon; Docker docs | MySQL 8.0.32+ or MariaDB 11.4+ only (no Postgres); queue default `sync` | PostgreSQL only; prefork workers + cron threads | MongoDB + Redis (BullMQ); plugin services |
| Custom fields | JSON metadata; rebuild diffs the schema, so real columns/tables | EAV: `attributes` + typed `attribute_values`; only Lead/Person/Org/Quote | `x_` models/fields (runtime DDL) and `Properties` (JSONB, definition on a container) | `properties` field groups; values embedded in Mongo docs |
| Timeline / audit | Stream notes (JSON); `audited` fields keep was/became in JSON; action history | System activities with JSON old/new; no read audit | Chatter messages + tracked fields (typed old/new rows) + activities; no generic audit | `logs` module present (not examined) |
| Permissions | Roles x scope x C/R/E/D/stream x all/team/own/no; field-level; capability flags; baseline role | Role `all`/`custom` ACL keys; per-user scope global/group/individual | Groups -> `ir.access` rows with domains (v20); `groups=` on fields; sales teams | Module/action permission groups (not examined) |
| Automation | Hooks, Formula, webhooks in core; Workflows/BPM are paid | `workflows` table, 4 entities, runs inline | `base_automation`: many triggers incl. time, message, webhook | Core `automations` (graph, executions, AI agents) |
| Job engine | DB `job` table, queues q0/q1/e0/m0 + groups, cron or daemon | Laravel queue + scheduler (one entry registered) | `ir.cron` + trigger rows, `SKIP LOCKED`, no retry queue | BullMQ |
| Email sync | IMAP group + personal accounts; UID state; Message-ID dedupe; Gmail OAuth is paid | One IMAP mailbox or SendGrid parse; rescans 10 days / 5 min | `fetchmail` IMAP/POP + Gmail/Outlook XOAUTH2; alias routing; advisory-lock dedupe | Cloudflare Email Routing worker; no Gmail/IMAP provider found |
| Calendar | Paid Google Integration add-on | Separate 2024 package (2-way + Meet) | Native Google + Microsoft 2-way sync | None found |
| API | REST v1, API users (key/HMAC), OpenAPI, HMAC webhooks, OAuth2 server | None in core; separate `krayin/rest-api` | JSON-2 bearer keys; RPC deprecated; webhook action/trigger | GraphQL via Apollo gateway |
| Search | LIKE filters + opt-in DB full-text + global search | LIKE only | ILIKE + unaccent + trigram indexes | No engine dependency found |
| Import / dedupe | CSV mapping, upsert, duplicate check, idle mode, revert | DataTransfer batches, per-row validation | `base_import` mapping, External-ID upsert, merge wizards | `import-export` module |
| Extension model | Modules, `custom/` overlay, zip extensions | `packages/Webkul/*`, Concord proxies | Addons with manifest, `_inherit` | Nx plugins (api + ui) |
| Tests / CI | PHPUnit ~195 unit + ~119 integration files, PHPStan 8, PHP 8.3-8.5 matrix, nightly MySQL + PG | Pest ~34 files + 36 Playwright specs in 15 shards | ~108 py test files (5 modules), ~136 JS tests, tours; CI on Odoo Runbot | ~349 Jest specs, ~35 workflows |
| Adopt as platform? | Not recommended (hybrid possible) | No | No (best reference) | No |

Concept mapping (how each product names what Beacon calls deals, accounts, prospects, activities):

| Beacon concept | EspoCRM | Krayin | Odoo |
|---|---|---|---|
| Account | Account | Organization | `res.partner` (company) |
| Prospect / contact | Lead, Contact | Person | `res.partner` (person) or lead contact fields |
| Deal | Opportunity | Lead (pipeline + stage) | `crm.lead`, type opportunity |
| Raw lead | Lead (converts into Account + Contact + Opportunity) | none | `crm.lead`, type lead |
| Task / meeting / call | Task, Meeting, Call | Activity types | `mail.activity`, `calendar.event` |
| Note / email | Stream Note, Email | Activity note, `emails` | `mail.message` (comment, email) |

## 2. EspoCRM

### Basics
- PHP 8.3-8.5; MySQL 8, MariaDB 10.6+ or PostgreSQL 15+ ([README](https://github.com/espocrm/espocrm/blob/master/README.md), [composer.json](https://github.com/espocrm/espocrm/blob/master/composer.json)).
- AGPL-3.0: fine internally; a modified network-facing fork owes source to its users. The official add-ons (Advanced Pack = Reports/Workflows/BPM, Sales Pack, Google Integration, MailChimp) are paid licenses that expire and renew ([vendor FAQ](https://www.espocrm.com/help/advanced-pack-split-up-faq)); term length and price not verified.
- Mature: repo since 2014, 3.5k stars, ~1k forks, ~70 listed contributors. Releases 9.0 (Jan 2025), 9.1 (May 2025), 9.2 (Sep 2025), 9.3 (Feb 2026), 10.0 (Jul 2026) ([10.0.0 notes](https://github.com/espocrm/espocrm/releases/tag/10.0.0)).
- Deploy: classic web stack plus cron or `daemon.php`; Docker and script installers are documented; optional WebSocket server (ZeroMQ).

### Data model
- Core objects: Account, Contact, Lead, Opportunity, Case, Task, Meeting, Call, Email, Document, Campaign, MassEmail, TargetList ([entityDefs](https://github.com/espocrm/espocrm/tree/master/application/Espo/Modules/Crm/Resources/metadata/entityDefs)). 10.0 adds several pipelines per entity type (Pipeline/PipelineStage records keyed by entity type and status field).
- Everything is JSON metadata merged core -> module -> `custom/`; the admin Entity/Field Manager writes `custom/Espo/Custom/Resources/metadata` ([doc](https://docs.espocrm.com/development/metadata/)).
- Rebuild compares desired and actual schema with Doctrine DBAL and emits DDL, so custom fields and entities are real columns/tables, named with a `c`/`C` prefix ([SchemaManager.php](https://github.com/espocrm/espocrm/blob/master/application/Espo/Core/Utils/Database/Schema/SchemaManager.php), [NameUtil.php](https://github.com/espocrm/espocrm/blob/master/application/Espo/Tools/EntityManager/NameUtil.php)).
- Links: belongsTo, hasMany, hasChildren, belongsToParent (polymorphic parentId/parentType), manyMany with generated middle tables.
- Timeline = Stream: a Note entity (Post, Create, CreateRelated, Update, Assign, Relate, Unrelate, EmailReceived, EmailSent) with a JSON payload; entities opt in with a stream flag.
- Audit: fields flagged audited write Update notes holding was/became in JSON ([Service.php](https://github.com/espocrm/espocrm/blob/master/application/Espo/Tools/Stream/Service.php)); role `auditPermission` exposes an Audit Log view; a separate action-history entity stores user actions with IP and token. JSON means no SQL reporting on field history [2nd: [forum thread](https://forum.espocrm.com/forum/general/123645-how-to-create-a-report-based-on-stream-audited-field-changes)].

### Permissions
- Per scope: create/read/edit/delete/stream with levels all/team/own/no, field-level read/edit overrides, plus capability flags (assignment, export, mass update, data privacy, follower management, audit, mention, lock, group email accounts) ([doc](http://docs.espocrm.com/administration/roles-management/)).
- Users get roles directly and via Teams; the most permissive wins. A baseline role (9.2+) sets a floor for all internal users; collaborators (9.0+) add per-record access. Open access is simply "all" on every scope.

### Workflows and automation
- Open-source tree: PHP hooks (late after-save hooks added in 10.0), Formula scripting for before-save and API before-save ([doc](https://docs.espocrm.com/administration/formula/)), scheduled jobs, lead-capture forms, webhooks.
- A grep of the tree finds no workflow/BPM engine: Workflows, BPM flowcharts and Reports are the paid [Advanced Pack](https://www.espocrm.com/extensions/advanced-pack/).
- Jobs: DB `job` table with queue (q0, q1, e0 for email, m0 parallel), group (same group runs one by one), attempts, execute time; scheduled jobs use cron expressions ([scheduledJobs.json](https://github.com/espocrm/espocrm/blob/master/application/Espo/Resources/metadata/app/scheduledJobs.json), [doc](https://docs.espocrm.com/development/jobs/)).
- Runs from a per-minute cron or the pcntl daemon with an optional parallel pool. `Core/Job/Processing` also contains enqueue/worker daemons and a RabbitMQ publisher/consumer that I could not find documented [src only].
- Webhooks: subscription rows per `Entity.create|update|delete|fieldUpdate.field`, created by API users or admins, batched JSON arrays, HMAC-SHA256 `Signature` header, retries on transient errors, 410 deletes the hook, local addresses blocked unless allow-listed ([doc](https://docs.espocrm.com/administration/webhooks/)).

### Email, calendar, API
- IMAP only, via Group (shared) and Personal accounts polled by cron. Per-folder state = UIDVALIDITY + last UID + last date, with a force-by-date fallback ([Fetcher.php](https://github.com/espocrm/espocrm/blob/master/application/Espo/Core/Mail/Account/Fetcher.php)).
- One Email row is shared even when several mailboxes fetch it; dedupe is on Message-ID ([DefaultDuplicateFinder.php](https://github.com/espocrm/espocrm/blob/master/application/Espo/Core/Mail/Importer/DefaultDuplicateFinder.php)).
- Parent record is guessed in order: References header, replied-to mail, from, reply-to, to. Address lookup prefers Contact (then its Account unless B2C mode), then Account, then Lead ([DefaultParentFinder.php](https://github.com/espocrm/espocrm/blob/master/application/Espo/Core/Mail/Importer/DefaultParentFinder.php)).
- Group accounts support email-to-case with direct, round-robin or least-busy assignment, auto-reply and filters ([doc](https://docs.espocrm.com/administration/emails/)).
- Gmail OAuth, Google Calendar and Contacts = paid [Google Integration](https://www.espocrm.com/extensions/google-integration/). Core has generic admin-level OAuth providers for server-to-server calls ([issue 3321](https://github.com/espocrm/espocrm/issues/3321)), OIDC sign-in, and an internal calendar with ICS.
- API: REST `api/v1`; API users with key, HMAC or basic auth and their own role; OpenAPI generated from metadata incl. custom fields (9.3+); built-in OAuth2 authorization server; client libraries in 7 languages ([doc](https://docs.espocrm.com/development/api/)).

### Search, import/export, audit
- Search: list filters are LIKE over configured fields; full-text is opt-in per entity on database MATCH (Postgres equivalent), plus global search; no external engine ([doc](https://docs.espocrm.com/user-guide/text-search/)).
- Import: column mapping, create / create+update / update-only with update-by fields, duplicate checks (`duplicateCheckFieldList`, e.g. name + email on Lead), idle mode via cron, revert of created rows ([doc](https://docs.espocrm.com/administration/import/)). Export CSV/XLSX is gated by a role flag; record merge exists.

### Code organisation and testing
- Backend `application/Espo/{Core,ORM,Tools,Modules/Crm,Hooks,Classes,Entities,Controllers,Resources/metadata}`: Core is the framework, Tools are feature slices (Import, Stream, Email, Pipeline, OAuthServer); JSON Schemas describe metadata for IDE help.
- Frontend `client/src` (~750 views) + `client/modules/crm`, custom framework with nested views and DI. Extensions are zips whose files overlay the app ([doc](https://docs.espocrm.com/development/extension-packages/)).
- Tests: PHPUnit unit + integration against a real DB, PHPStan level 8 on PHP 8.3/8.4/8.5, `tsc --noEmit`, nightly integration on MySQL 8.4 and PostgreSQL 17 ([workflows](https://github.com/espocrm/espocrm/tree/master/.github/workflows)).

### Borrow / avoid
- Borrow: one metadata registry driving DB, API, OpenAPI and UI; Message-ID dedupe + parent-finder order; per-folder UID state; webhook contract; queue names + job groups.
- Avoid: JSON-only audit; overlay-style extensions; paywalled workflows and Google sync.

### Adopt-as-platform: not recommended (a hybrid is possible)
- Blockers: PHP + bespoke JS framework vs a Python/React team, so Aircall, tl;dv/Fireflies, Instantly, RB2B/RecoTap, ClickUp, Qdrant/Drive, the OpenAI assistant and Google Chat/web push become PHP code or Python sidecars on REST + webhooks.
- Gmail OAuth, Calendar sync, Workflows and Reports are paid, renewable add-ons. Our React screens (assistant, briefs) would sit outside Espo's UI. Migration of 61k activities and 7.5k recordings onto Call/Meeting/Note/Email/Attachment is its own project.
- Not blockers: open access (all-level roles), Postgres support, AGPL for internal use.
- Rough effort [est]: 6-9 engineer-months for a hybrid at parity, dominated by integrations.

## 3. Krayin CRM

### Basics
- Laravel 12 on PHP 8.3, MIT, 24k stars, 1.7k forks, ~67 contributors; v2.2.0 on 2026-03-17, v2.2.7 on 2026-10-16 ([CHANGELOG](https://github.com/krayin/laravel-crm/blob/2.2/CHANGELOG.md)).
- Needs MySQL 8.0.32+ or MariaDB 11.4+ and a 4G PHP memory limit; no Postgres ([requirements](https://devdocs.krayincrm.com/2.2/introduction/requirements.html)).
- 2026 releases are mostly security hardening plus UI features (notifications, mega search, MariaDB support, Google Contacts export). The repo ships agent skills (`AGENTS.md`, `.claude`).

### Data model
- "Lead" is the deal: title, value, status and a required Person, placed in a pipeline stage with source and type; there is no lead-to-opportunity step. Contacts are Persons, accounts are Organizations; products, quotes, warehouses are first-class ([Lead migrations](https://github.com/krayin/laravel-crm/tree/2.2/packages/Webkul/Lead/src/Database/Migrations)).
- Activities (note, call, meeting, lunch, file, email, system) attach to records through pivot tables, with a JSON `additional` column and an `is_done` flag; I found no separate task entity.
- Custom fields are EAV: `attributes` plus `attribute_values` with text/boolean/integer/float/datetime/date/json columns keyed by entity type, id and attribute ([migration](https://github.com/krayin/laravel-crm/blob/2.2/packages/Webkul/Attribute/src/Database/Migrations/2021_04_06_122751_create_attribute_values_table.php)).
- Only models using the `CustomAttribute` trait (Lead, Person, Organization, Quote) get admin-defined fields; a new entity type needs a package and migrations ([doc](https://devdocs.krayincrm.com/2.2/custom-attributes/custom-attribute.html)).
- Audit: a `LogsActivity` trait writes system activities with JSON old/new values ([trait](https://github.com/krayin/laravel-crm/blob/2.2/packages/Webkul/Activity/src/Traits/LogsActivity.php)); write-only and unqueryable.

### Permissions
- Roles are `all` or `custom` with a flat tree of 118 ACL keys. Separately each user has a view scope (global, group, individual) that filters lists through the Bouncer helper ([Bouncer.php](https://github.com/krayin/laravel-crm/blob/2.2/packages/Webkul/Admin/src/Bouncer.php)). No field-level rules found.

### Workflows and automation
- A `workflows` row stores entity type, event, JSON conditions and JSON actions. Trigger entities: leads, activities, persons, quotes (create/update/delete) ([workflows.php](https://github.com/krayin/laravel-crm/blob/2.2/packages/Webkul/Automation/src/Config/workflows.php)).
- Lead actions: update lead or person, email person or owner, add tag, add note, trigger webhook.
- Execution is inline in the request via an event listener; exceptions are only logged, no queue, no retry ([Entity.php](https://github.com/krayin/laravel-crm/blob/2.2/packages/Webkul/Automation/src/Listeners/Entity.php)).
- Webhooks exist only as that action, behind an SSRF guard that re-resolves DNS and pins the connection, redirects included ([WebhookService.php](https://github.com/krayin/laravel-crm/blob/2.2/packages/Webkul/Automation/src/Services/WebhookService.php)).
- Queue default is `sync`; the scheduler registers one task, the inbound-mail poll ([console.php](https://github.com/krayin/laravel-crm/blob/2.2/routes/console.php)).

### Email, calendar, API
- One mailbox: IMAP credentials live in admin configuration, or SendGrid Inbound Parse as a push driver ([doc](https://devdocs.krayincrm.com/2.2/digging-deeper/email-inbound-parse.html)). No per-user sync; Gmail needs an app password.
- A command every 5 minutes re-reads the last 10 days of every leaf folder. Dedupe is a unique `message_id`; threads follow In-Reply-To/References stored as JSON and matched with LIKE; person/lead links are nullable FKs ([processor](https://github.com/krayin/laravel-crm/blob/2.2/packages/Webkul/Email/src/InboundEmailProcessor/WebklexImapEmailProcessor.php)).
- Calendar: internal activities with ICS output. Two-way Google Calendar + Meet is a separate package last pushed in 2024 ([repo](https://github.com/krayin/krayin-google-integration)); Google Contacts export is built in since 2026.
- API: `routes/api.php` is a stub. REST comes from the separate [`krayin/rest-api`](https://github.com/krayin/rest-api) (Sanctum, Swagger docs, Playwright API tests), pinned to a core version ([doc](https://devdocs.krayincrm.com/2.2/api/getting-started-with-the-api.html)).

### Search, import/export, audit
- Search is LIKE in repositories and data grids. DataTransfer imports persons, leads, products from CSV/XLSX via `imports` and `import_batches` tables with a validation strategy, allowed-error budget and a queued chain (validate, import, link, index, complete); email/phone duplicates are rejected ([Importer](https://github.com/krayin/laravel-crm/blob/2.2/packages/Webkul/DataTransfer/src/Helpers/Importers/Persons/Importer.php)). I did not verify a column-mapping UI.

### Code organisation and testing
- Each feature is a package under `packages/Webkul/<Name>/src` (Config, Contracts, Database/Migrations, Http, Models, Repositories, Resources, Routes) wired by Concord model proxies. The Admin package holds nearly all UI (~580 files; Blade components with Vue islands) ([architecture](https://devdocs.krayincrm.com/2.2/architecture/overview.html)).
- Tests: Pest on MySQL 8.0 (34 files, heavy on security regressions such as webhook SSRF, HTML sanitising, enumeration) plus 36 Playwright specs sharded 15 ways ([ci.yml](https://github.com/krayin/laravel-crm/blob/2.2/.github/workflows/ci.yml)).

### Borrow / avoid
- Borrow: the tiny workflow schema (event + JSON conditions/actions) as right-sized for 23 users; the SSRF-guarded HTTP client; import batch tables; security-regression test style.
- Avoid: EAV, inline execution, single-mailbox polling, MySQL-only.

### Adopt-as-platform: no
- Blockers: MySQL/MariaDB only (Beacon is on Postgres); one shared mailbox, no per-user Gmail or Calendar; no first-party API; four workflow entities with no retries; thin audit and search.
- We would build email, calendar, ACL and automation ourselves, in PHP. Rough effort [est]: 10+ engineer-months, so worse than the rewrite.

## 4. Odoo CRM (Community: `crm` + `mail` + `base_automation`)

### Basics
- Python 3.12-3.14, PostgreSQL 16+, LGPL-3.0 ([release.py](https://github.com/odoo/odoo/blob/20.0/odoo/release.py)); 55k stars, ~34k forks, ~4.3k contributors; one major per autumn (17.0 to 20.0 branches).
- Odoo 20 is reported as announced on 2026-09-24 [2nd: [Softomate](https://www.softomatesolutions.com/blog/odoo-20-new-features/), [Cybrosys](https://www.cybrosys.com/odoo/odoo-20-features/)]; I verified only the branch state in source.
- `crm` depends on `base_setup`, `sales_team`, `mail`, `calendar`, `resource`, `utm`, `contacts`, `digest`, `phone_validation` ([manifest](https://github.com/odoo/odoo/blob/20.0/addons/crm/__manifest__.py)).
- Absent from the Community repo (checked in `addons/`): `voip`, `web_studio`, `marketing_automation`, `appointment`, `documents`, `knowledge`, `sign`, `helpdesk`, `ai`.

### Data model
- One model, `crm.lead`, is both lead and opportunity (type field, 2.9k lines), with stages, sales teams, lost reasons, tags and recurring revenue ([crm_lead.py](https://github.com/odoo/odoo/blob/20.0/addons/crm/models/crm_lead.py)). Accounts and contacts are `res.partner`; meetings are `calendar.event`; to-dos are `mail.activity`.
- Each sales team has an email alias that creates leads for it, plus capacity-based auto assignment and predictive lead scoring from per-team win/loss frequency tables.
- Duplicate detection looks at email domain, normalised phone and shared commercial entity, and returns nothing for a key that matches 21 or more records, so overly common keys never flood the list.
- Custom fields, two ways: developer-mode admins create `x_` models/fields as records and the ORM alters the database at runtime ([ir_model.py](https://github.com/odoo/odoo/blob/20.0/odoo/addons/base/models/ir_model.py)); or the `Properties` field stores values in one JSONB column while the definition lives on a container record, for leads the sales team ([fields_properties.py](https://github.com/odoo/odoo/blob/20.0/odoo/orm/fields_properties.py)).
- Timeline = chatter: `mail.thread` gives each record messages (generic model + res_id), followers, attachments; `mail.activity.mixin` adds scheduled activities.
- Audit: fields with `tracking=` produce a tracking message with typed old/new values (`mail.track.mixin`); a duration mixin records time per stage. Untracked fields and reads are not audited; the OCA `auditlog` module fills the gap.

### Permissions
- Groups imply other groups. In 20.0 a single `ir.access` model replaced `ir.model.access` and `ir.rule` (neither model exists in the tree): one row per model, group, CRUD subset and optional domain, additive across groups ([security doc source](https://github.com/odoo/documentation/blob/20.0/content/developer/reference/backend/security.rst), [crm access rows](https://github.com/odoo/odoo/blob/20.0/addons/crm/security/ir.access.csv)).
- Field-level security is a `groups=` attribute. CRM defaults give salespeople own-or-unassigned leads and a separate group sees all; for open access, grant the all-leads group.

### Workflows and automation
- `base_automation` rules pick a model and trigger: stage/user/tag/state/priority set, create, create or edit, delete, archive, UI change, time-based (date field, after create, after last update), message received or sent, or inbound webhook ([source](https://github.com/odoo/odoo/blob/20.0/addons/base_automation/models/base_automation.py)).
- Actions are server actions: update or create record, run Python, send message, log note, create activity, add followers, send webhook.
- Mechanism: the module patches model `create/write/unlink` at registry load and runs actions in the same transaction; pre- and post-domains detect transitions; time-based rules run from a cron. Inbound webhooks use a UUID URL with rotation.
- The outbound webhook action posts after commit, fire-and-forget with a 1-second timeout and no retry ([ir_actions.py](https://github.com/odoo/odoo/blob/20.0/odoo/addons/base/models/ir_actions.py)).
- Jobs: `ir.cron` rows claimed with `FOR NO KEY UPDATE SKIP LOCKED`, one-shot trigger rows for "run soon", progress checkpoints for batch crons, Postgres NOTIFY wake-ups ([ir_cron.py](https://github.com/odoo/odoo/blob/20.0/odoo/addons/base/models/ir_cron.py)). No per-task retry queue; OCA `queue_job`, which has a 20.0 branch, supplies one ([OCA/queue](https://github.com/OCA/queue)).

### Email, calendar, API
- Incoming mail uses instance-level `fetchmail.server` records (IMAP, POP, local; not per user) polled every 5 minutes with the UNSEEN flag as cursor, 50 messages per server per run; Gmail and Outlook modules add XOAUTH2 ([fetchmail.py](https://github.com/odoo/odoo/blob/20.0/addons/mail/models/fetchmail.py), [Gmail](https://github.com/odoo/odoo/blob/20.0/addons/google_gmail/models/fetchmail_server.py)).
- `message_process` drops duplicates by Message-ID and takes a Postgres advisory transaction lock on it to serialise concurrent workers. `message_route` matches a reply to a thread via up to 32 References/In-Reply-To ids, else uses the alias or server target model, where `crm.lead.message_new` creates the lead ([mail_thread.py](https://github.com/odoo/odoo/blob/20.0/addons/mail/models/mail_thread.py)).
- A lead links to a partner by normalised email; there is no per-user mailbox sync (the `crm_mail_plugin` add-in lets a user push a mail to a lead by hand).
- Calendar: `google_calendar` and `microsoft_calendar` give two-way per-user sync with Google incremental sync tokens, an indexed `google_id` and a `need_sync` flag, driven by a 12-hour cron and by opening the calendar; I saw no push channel ([res_users.py](https://github.com/odoo/odoo/blob/20.0/addons/google_calendar/models/res_users.py)).
- API: JSON-2 at `/json/2/<model>/<method>` with bearer API keys, user permissions applied, per-database `/doc` ([source](https://github.com/odoo/documentation/blob/20.0/content/developer/reference/external_api.rst)). XML-RPC/JSON-RPC are deprecated since 19.0; the `db` service is gone in 20; `common`/`object` are due for removal in Odoo 22 ([RPC doc](https://www.odoo.com/documentation/20.0/developer/reference/external_rpc_api.html)). The "custom plan only" note concerns Odoo Online, not self-hosting.

### Search, import/export, audit
- Search is ILIKE with unaccent and `pg_trgm` indexes on names/emails; no full-text engine in the code I grepped.
- Import (`base_import`): CSV/XLSX, guessed column mapping, test step, upsert on External ID ([doc](https://www.odoo.com/documentation/19.0/applications/essentials/export_import_data.html)). Duplicate leads are flagged and merged with a wizard.

### Code organisation and testing
- ~640 addons; framework in `odoo/` (ORM in `odoo/orm/`, `http.py`, `service/`), core models in `odoo/addons/base`. An addon = manifest + models + XML views + security + data + static + tests, extended with `_inherit` and view xpath. Web client is OWL under `addons/web/static/src`.
- Tests use `odoo.tests` (TransactionCase, HttpCase with browser tours) and Hoot for JS. CI runs on Odoo's own Runbot, with no GitHub workflows. The repo also ships agent skills (`skills/`).

### Borrow / avoid
- Borrow: tracked-field messages, advisory-lock dedupe, References routing, sync-token calendar sync, `SKIP LOCKED` claiming with checkpoints, Properties-style custom fields, trigger vocabulary with pre/post filters, time-in-stage, duplicate-key cardinality cap.
- Avoid: runtime DDL by users, monkey-patched ORM, in-transaction actions, UNSEEN-flag cursors, framework gravity.

### Adopt-as-platform: no (best reference for mechanics)
- Blockers: Odoo is an ERP framework, so Beacon would run its `mail`/`calendar`/`contacts` stack and OWL UI; keeping React means using it headless through JSON-2 and losing most benefits.
- Every integration becomes an addon (ORM, XML, groups) and async work needs OCA modules. Yearly majors need custom-module migrations, and 20.0 just changed the access model and RPC.
- No per-user Gmail sync; Studio, VoIP and AI agents are Enterprise. Python and Postgres match, which helps.
- Rough effort [est]: 6-10 engineer-months plus a permanent framework tax.

## 5. Erxes (short)
- Erxes 3.4.1 is a rebuilt "experience operating system": Nx monorepo, `backend/core-api` plus `backend/plugins/*_api` (frontline, sales, operation, content), Apollo Federation gateway, tRPC between services, MongoDB, Redis + BullMQ, React UI with Module Federation ([README](https://github.com/erxes/erxes), [docs](https://erxes.io/docs/introduction)).
- Core: contacts, products, segments, properties, automations, import/export, documents. Frontline: inbox, tickets, forms, knowledge base. Sales: deals and pipelines.
- License: AGPL-3.0 plus a bar on hosting it as a competing SaaS, and a separate EE license for plugins marked EE-only ([LICENSE.md](https://github.com/erxes/erxes/blob/main/LICENSE.md)).
- Email arrives through a Cloudflare Email Routing worker that posts signed payloads, with a size cap and queue retry ([mail-worker](https://github.com/erxes/erxes/tree/main/cloudflare/mail-worker)). Providers found: Facebook, Instagram, Discord, Telegram, calls and that mail path; no Gmail/IMAP sync or calendar.
- Tests: ~349 Jest specs and one CI workflow per plugin.
- Verdict: no (Mongo/GraphQL/Node, v3 re-architecture, license limits, none of the Google integrations). Borrow only the signed, size-limited, retry-aware inbound-mail payload idea.

## 6. Integration carry-over matrix (what Beacon would still have to write)

| Beacon need | EspoCRM | Krayin | Odoo CE |
|---|---|---|---|
| Google sign-in | Generic OIDC in core | Custom | `auth_oauth` ships a Google provider |
| Gmail shared inbox | IMAP group account; OAuth needs paid add-on | One IMAP mailbox, app password | `fetchmail` Gmail XOAUTH2 + alias routing |
| Personal Gmail sync | Personal IMAP accounts (OAuth paid) | No | No (manual plugin only) |
| Google Calendar | Paid add-on | Separate 2024 package | Native two-way |
| Instantly campaigns + webhooks | Custom endpoint via API user | Custom route | Custom controller or automation webhook |
| Aircall calls, recordings, transcripts | Custom into Call + attachments | Custom | Custom (`mail.call.artifact` covers in-app calls only) |
| tl;dv, Fireflies, RB2B, RecoTap, ClickUp | Custom | Custom | Custom |
| Qdrant search over Drive | Sidecar | Sidecar | Sidecar |
| OpenAI assistant, AI tasks, briefs | Python sidecar | Python sidecar | In-process possible; AI agents not in Community |
| Google Chat, web push | Custom; WebSocket notifications only | Custom; Reverb/Pusher realtime | Web push native (`mail_push`); Chat custom |
| Scheduled email reports | Paid Reports, or custom job | Custom | `digest` KPI emails + cron |

Takeaway: a platform saves only the CRUD, ACL, timeline, import and UI layer that GTM-tool already has, while forcing a new stack and a rewrite of working Python integration code.

## 7. Borrow / Avoid for Beacon

**Borrow**
1. One metadata registry per entity (fields, types, audited flag, import mapping, duplicate keys) generating API, OpenAPI, forms and import (Espo); validate it with JSON Schema.
2. Custom fields as JSONB plus a definition table with GIN indexes, promoting hot fields to real columns through Alembic (Odoo `Properties` idea, Espo's real-column outcome).
3. Timeline as one event table (subject, kind, actor, payload) plus relational typed `field_change` rows (Odoo tracking) written from a flush hook for audited columns; reuse Espo's event kinds.
4. Mail ingest: one canonical email row shared by all mailboxes; unique Message-ID plus advisory lock (Odoo); per-folder UIDVALIDITY/last-UID/date fallback state (Espo; Gmail history id on the API); linking order References -> reply -> from/reply-to/to -> Contact -> Account -> Lead; noise filters; round-robin assignment for the shared inbox.
5. Calendar: Google sync tokens per calendar, indexed `google_id`, `need_sync` flag, full resync on token expiry, scheduled plus on-open triggers.
6. Automation: Odoo's trigger vocabulary with pre/post filters for transitions; time-based triggers with a `last_run` checkpoint; Krayin-sized JSON conditions/actions storage; run via transactional outbox + Celery with an execution log.
7. Outbound webhooks: Espo's contract (event subscriptions incl. field-update, skip-own, batching, HMAC `Signature` with webhook id, retry matrix, 410 unsubscribe, allow-list) plus Krayin's DNS-pinned SSRF guard. Inbound: per-rule secret URL with rotation (Odoo) plus HMAC.
8. Jobs: Espo-style named queues and groups mapped to Celery queues and per-account/per-deal locks; Odoo-style `SKIP LOCKED` claim and progress checkpoints for batch scans.
9. API: scoped API keys tied to roles (Espo API users, Odoo bearer keys), generated OpenAPI, and a contract-test collection (Krayin's Playwright API tests).
10. Import: update-by keys, idle mode, revert, per-entity duplicate field list, batch tables with an error budget (Krayin), Odoo's test-then-import step, and Odoo's cap on match cardinality for duplicate keys.
11. Capability flags despite open access (export, mass update, audit view, delete) and field-level read/edit for sensitive fields; Espo's baseline-role idea.
12. Pipelines: several per entity with stage-to-status mapping (Espo 10), time-in-stage (Odoo), rotten-days (Krayin).

**Avoid**
1. EAV with typed value columns (Krayin): slow filters, no per-field indexes.
2. JSON-only audit or timeline payloads (Espo notes, Krayin activities): unreportable.
3. Runtime DDL triggered by end users (Odoo `x_`, Espo rebuild) beside Alembic: drift, locks.
4. Inline or in-transaction automation with log-only failures (Krayin listener, Odoo patched ORM), and fire-and-forget webhooks without retry.
5. Mailbox state kept in user-visible flags (Odoo UNSEEN) or blind time-window rescans (Krayin).
6. File-overlay or monkey-patch extension models; use explicit plugin entry points.
7. Paywalled essentials and license traps (Espo add-ons, Odoo Enterprise, Erxes EE and SaaS clause); AGPL is low-risk for internal use but obliges a source offer to remote users of a modified build, which matters if Beacon ever exposes the CRM externally.
8. Record-level ACL machinery (Espo teams/own, Odoo domains, Krayin view scope): the owner chose open access, so skip it.
9. Framework gravity (Odoo module web, Espo bespoke UI framework): keep integrations behind plain Python service interfaces.

## 8. Unverified or weak points
- Espo: add-on prices, Outlook support, whether the RabbitMQ job path is supported, Google as OIDC provider.
- Odoo: the 20.0 release date (second-hand), whether a Calendar push channel exists, AI features (not in the Community repo).
- Krayin: REST API endpoint coverage and any import column-mapping UI.
- Erxes: outbound webhooks, permissions and logs internals (not examined).
- Effort numbers are judgement calls: integrations dominate and are platform-independent.
