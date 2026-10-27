# Studio backend (Bao): practices to borrow for the CRM rewrite

> **Input to [PLAN.md](../PLAN.md).** Where a "for the CRM" suggestion here differs from the plan, the plan decides. For example, this note may suggest keeping Celery; the plan recommends Procrastinate, with Celery as the fallback.

Read-only survey of `/Users/sarthak/Documents/bao` on branch `llmGuard` @ `90421e5f3` (2026-08-18), a working tree with 38 uncommitted changes. Line numbers refer to that working tree.
Paths are relative to the Bao root. `cullinan/…` means `/Users/sarthak/Documents/cullinan` (branch `llmGuard` @ `59cb89891`), which was read only for the frontend contract.
Neither checkout was modified, and no secret values are reproduced here. This is a companion to [current-state.md](current-state.md), which it cites for the CRM's current problems.

## Stack summary

Bao is a Yarn 4 + Turborepo monorepo (`package.json`, `turbo.json`) of 11 apps. Its core services are Node 22 (`.nvmrc`) Koa 2 apps written in Babel-compiled JavaScript with decorators:
**spyder** (orgs, auth/RBAC, Studio CRUD and the public webhook ingress), **matrix** (knowledge graphs and Implementation Studio projects, and the only service with an OpenAPI spec), **blackbox** (the connector hub: about 800 YAML connectors, OAuth, encrypted credentials and a webhook-event ledger) and **copilot** (the agent and workflow runtime, plus a scheduler pod).
Alongside them sit ai-gateway, media, abacus and a few Python services, of which `apps/llm_guardrail` is FastAPI. Shared code lives in `packages/`: `@repo/lib` (Mongo, JWT, errors, logger, metrics, tracing, worker utilities) and strict-TypeScript engines (`envelope` for RabbitMQ, `@bao/scheduler`, `@bao/workflow-engine`).
Data sits in MongoDB through Mongoose 6, with no relational database and no migration framework, next to Redis, RabbitMQ, Elasticsearch/OpenSearch, Qdrant, Neo4j and S3.
Delivery is one multi-stage Dockerfile pruned per app, one Helm chart (`infra/beacon`) with sops/KMS-encrypted per-environment overlays, and a monitoring chart (OTel, Prometheus, Tempo, Alloy). The repo has no CI configuration.
Bao's stack is far from the CRM's FastAPI, Postgres and Celery, so what transfers is patterns, not code.

## Practices at a glance

| Practice | Where (path) | Adopt / Adapt / Avoid | Why it matters for the CRM |
|---|---|---|---|
| Thin router → controller → service → model; services get an explicit context, never the HTTP object | `apps/spyder/src/components/CLAUDE.md:9-28`, `apps/matrix/src/components/graphNode/controller.js:5-12` | Adopt | `app/api` does its own persistence today (current-state.md §2.1) |
| Layering by convention only: one `models` barrel, no import rules, 1.9k-line services | `apps/spyder/src/models/index.js`, `apps/spyder/.eslintrc` | Avoid | Enforce boundaries with import-linter in CI, and set file-size budgets |
| Cross-cutting concerns as decorators (permission, validation, pagination, response) | `apps/spyder/src/decorators/controller.js`, `apps/spyder/src/decorators/permissions.js` | Adapt | Maps onto FastAPI dependencies; make deny the default |
| Auth and permission checks attached per route, opt-in | `apps/spyder/src/components/client/core/router.js:76-100` | Avoid | Routes that miss the check are open in Bao (§11) |
| Server-side session row behind the JWT `jti`, so logout revokes it | `apps/spyder/src/repository/auth/index.js:30-50,81-139` | Adapt | Replaces the CRM's localStorage bearer token; use a shorter TTL and throttle the last-seen writes |
| httpOnly session cookie set by a BFF | `cullinan/apps/studio/lib/server/heimdall.js:215-223` | Adopt | Stops an XSS bug from stealing the session (current-state.md §2.5) |
| Tenant scope by `orgId` convention, with client `filters` JSON spread into queries | `apps/matrix/src/components/graphNode/service.js:94`, `apps/spyder/src/decorators/controller.js:60-87` | Avoid | The CRM is single-tenant; accept only allow-listed filter fields |
| Optimistic concurrency (`__v`) mapped to 409 | `apps/spyder/src/middleware/errorHandler.js:10-16`, `apps/spyder/src/components/client/core/triggers/service.js:128` | Adopt | Concurrent deal edits overwrite each other silently today |
| Per-entity version history with actor and restore | `apps/spyder/src/models/plugins/versionPlugin.js:55-93,322-384` | Adapt | Gives deals and accounts an audit trail; write it in the same transaction |
| Partial unique indexes as the idempotency backstop | `apps/spyder/src/models/schema/meetInfo.js:105-108`, `apps/spyder/src/models/schema/credentialVault.js:52-58` | Adopt | CRM dedupe is check-then-insert (current-state.md §2.2) |
| Webhook ledger: verify, persist raw under a unique dedup key, then process; TTL | `apps/blackbox/src/components/events/consumer.js:71-265`, `apps/blackbox/src/models/schema/events.js` | Adopt | The CRM stores no raw payloads; a ledger makes redeliveries no-ops |
| Named, pure, fail-closed signature verifiers | `apps/blackbox/src/components/events/verifiers/index.js` | Adopt | One registry for Instantly, Fireflies, Aircall, tl;dv and RB2B |
| Webhook authentication that relies on a secret URL, or skips verification when headers are missing | (shared privately with the Studio owners) | Avoid | The CRM verifies every webhook with the provider's own mechanism and fails closed |
| OAuth refresh: expiry skew, atomic per-connection lock, proactive job, health states | `apps/blackbox/src/components/apps/auth/oauth2Strategy.js:374-428`, `apps/blackbox/src/jobs/refreshOAuthTokens.js` | Adopt | Keeps Gmail, Calendar and Drive tokens fresh for 23 users, and surfaces `needs_reauth` |
| Encrypted credential blob next to plaintext, indexed auth bookkeeping | `apps/blackbox/src/models/schema/connectors.js:4-20,65-71` | Adopt | One connections table replaces three token JSON blobs (current-state.md §2.4) |
| Unauthenticated encryption without key IDs | (shared privately) | Avoid | Use Fernet or AES-GCM with key versions |
| Encrypted OAuth `state` with a TTL and PKCE | `apps/blackbox/src/components/oauthFlow/service.js:27-50,192-203` | Adapt | Fits the Google connect flow; sign the state with an HMAC rather than CBC |
| Declarative YAML connectors plus an offline validator | `apps/blackbox/connectors/aircall.yaml`, `apps/blackbox/src/scripts/connectors/validate.js` | Avoid (wholesale) | About 12 integrations with custom sync logic; keep typed client modules |
| SSRF guard on outbound URLs | `apps/blackbox/src/components/apps/runtimes/ssrf.js` | Adopt | Protects enrichment and other URL fetches |
| Task and item rows with attempts, heartbeat, stale-lease reclaim, steps and logs | `apps/matrix/src/components/bulkTask/handlers/BaseHandler.js:52-54,376-437` | Adapt | Gets long work out of requests and job state out of JSON (current-state.md §2.3) |
| API pod launches a k8s Job per task | `apps/spyder/src/components/client/core/bulkTask/handlers/BaseHandler.js:124-199`, `infra/beacon/templates/spyder/role.yaml:10-13` | Avoid | Celery does this without cluster RBAC |
| Typed messages, manual ack, retry header, DLQ, one span per message | `packages/envelope/src/envelope/rabbitmq/envelope.ts:113-195`, `packages/envelope/src/postoffice/postOffice.ts:96-133` | Adapt | Use Celery `acks_late`, backoff and a dead status; Bao requeues immediately |
| Scheduler and workflow engines with leases, fencing and reapers | `packages/scheduler/src/engine/Scheduler.ts:81-114`, `packages/workflow-engine/src/engine/WorkflowEngine.ts:97-142` | Avoid | Overkill; keep only the split between persisting in the request and executing in a worker |
| One audit row per scheduled firing | `apps/copilot/src/models/schema/schedulerAuditLog.js:4-12` | Adapt | A unique `report_runs(report, scheduled_for)` row ends duplicate report emails |
| sops/KMS-encrypted per-env values in git, plus a Makefile with required vars and `diff` | `infra/Makefile:1-89`, `.sops.yaml` | Adopt | Prod values live outside git and went stale (current-state.md §2.7) |
| Shared Deployment helper: `/healthz` probes, `checksum/secret`, preStop, securityContext, PDBs | `infra/beacon/templates/_helpers.tpl:689-940`, `infra/beacon/templates/pdbs.yaml` | Adopt | One chart instead of two |
| One image, with the process role chosen by `POD_TYPE` | `apps/spyder/src/index.js:57-73` | Adopt | API, worker and beat come from one build |
| JSON logs with trace IDs, OTel, RED metrics by route template, job last-success gauge | `packages/lib/src/logger.js`, `packages/lib/src/tracing/register.js`, `packages/lib/src/metrics/index.js` | Adopt | Job health falsely reported success (current-state.md §2.3) |
| Tests mock the DB, "integration" suites included | `apps/matrix/src/components/bulkTask/__tests__/bulkTask.integration.test.js:1-9` | Avoid | A schema-enum bug passes its unit test (§8) |
| In-memory reference stores used as fakes behind ports | `packages/scheduler/src/store/InMemoryAttemptStore.ts` | Adapt | Fakes for provider clients |
| Hand-written OpenAPI and a hand-written frontend client | `apps/matrix/openapi.yaml`, `cullinan/apps/studio/lib/server/matrix/index.js` | Avoid | Generate both from FastAPI, and fail CI on drift |
| Per-folder agent guides with conventions | `apps/spyder/src/components/CLAUDE.md`, `apps/matrix/CLAUDE.md` | Adapt | Keep them short and checked; Bao's have drifted (§1) |

## 1. Stack, layout and module boundaries

- **Versions.** Node 22.13 (`.nvmrc`, `Dockerfile:1,28`), Yarn 4.14.1 (`.yarnrc.yml`), Turbo 2.9.6 and TypeScript 5.5.4 (`package.json`).
  - Spyder runs koa ^2.11, koa-router ^8, koa-body ^4, mongoose ^6.13.8, jsonwebtoken ^8.5, redis ^4, openai 6.2.0 and jest ^29. Some pins are stale: yup ^0.28, axios ^0.19 and eslint ^6 (`apps/spyder/package.json`).
  - The only FastAPI code is `apps/llm_guardrail`: FastAPI ^0.115, Poetry, ruff and black, pytest + httpx (`apps/llm_guardrail/pyproject.toml`).
- **Module shape.** A feature is `router.js` → `controller.js` (a static class with decorators) → `service.js` (plain async functions with no Koa `ctx`) → models (`apps/spyder/src/components/CLAUDE.md:9-28`).
  - Spyder splits by audience first (`client`, `admin`, `external`, `user`, `b2c`), then by feature, with 62 folders under `components/client/core/`.
  - Matrix splits by resource (`components/{graph,graphNode,project,…}`), each with its own `validation.js`. That's the cleaner of the two.
- **Explicit context (copy this).** Matrix's `stateOf(ctx)` builds `{orgId, branchId, by}` and passes it first to every service call (`apps/matrix/src/components/graphNode/controller.js:5-12`). Services never see HTTP, and `by` gives actor attribution for free.
- **Boundaries aren't enforced.**
  - Every model sits in one barrel and is imported as `'models'` (`apps/spyder/src/models/index.js`; `apps/spyder/CLAUDE.md`, "Models"). Any service can query any collection.
  - `apps/spyder/src/repository/` is vestigial: seven small modules. Services call Mongoose directly.
  - No ESLint config restricts imports; Spyder's `.eslintrc` is airbnb plus `plugin:security`. Matrix's guide notes that its lint script fails with `command not found: eslint` (`apps/matrix/CLAUDE.md:64-69`).
- **God files.** Under `apps/spyder/src`: `components/client/core/service.js` (1,900 lines), `components/user/service.js` (1,858), `components/client/core/bulkTask/handlers/knowledgeGraphHandler.js` (1,978) and `models/schema/org.js` (1,393). Bao doesn't solve the CRM's size problem.
- **Agent-facing docs.** There's a `CLAUDE.md` per app and per key folder (`apps/spyder/CLAUDE.md`, `apps/matrix/CLAUDE.md`, `apps/blackbox/src/CLAUDE.md`), plus handovers (`apps/matrix/HANDOVER.md`) and design docs with locked decisions (`docs/blackbox-connectors-events-design.md`).
  - They drift. The CRUD guide shows `new HttpResponse(201, {...})` (`apps/spyder/src/components/CLAUDE.md:230`), but the constructor is `(message, status, headers)` (`packages/lib/src/http.js:2`).
- **For the CRM.** Thin FastAPI `routers/` call `services/`, which take a `Ctx(user_id, request_id)` plus typed arguments and call `repositories/` (SQLAlchemy). An import-linter contract in CI forbids `routers` → `models`/`repositories` and `tasks` → `routers`.

## 2. API contracts

- **Requests.** `@ValidatePostRequest(yupSchema)` validates the body but doesn't swap in the cast result, so unknown keys pass through (`apps/spyder/src/decorators/controller.js:40-58`).
  - The documented update pattern is then `Object.assign(item, body)` (`apps/spyder/src/components/CLAUDE.md:155-162`).
  - The better local example is triggers: an explicit `allowedFields` list that includes `__v` (`apps/spyder/src/components/client/core/triggers/service.js:128`).
- **Responses.** `@ControllerMethod` writes whatever the service returns, often a raw Mongoose document, with a 200 (`apps/spyder/src/decorators/controller.js:5-35`). There are no response schemas, and list envelopes differ:
  - `{items, total}` in the guide;
  - `{count, data}` for commands (`apps/spyder/src/components/client/core/command/service.js:228`);
  - `{result, count}` for Matrix nodes (`apps/matrix/src/components/graphNode/service.js:99`).
- **Errors.** `HttpError(message, status, data)` (`packages/lib/src/errors.js`) becomes `{message}`. A Mongoose `VersionError` becomes a 409 that tells the user to copy their changes and refresh; `CastError` and `ValidationError` become 400 (`apps/spyder/src/middleware/errorHandler.js:10-46`).
- **Pagination.** `page` and `size`, plus raw-JSON `filters` and `sorts` (`apps/spyder/src/decorators/controller.js:60-87`). There's no size cap, and `size=-1` means everything (`packages/lib/src/branch.js:188-196`).
- **Versioning.** Every service mounts only `/api/v1` (`apps/spyder/src/router.js:13`; the Matrix, Blackbox and Copilot routers match).
  - `/api/v2/*` exists only in Cullinan's Next.js BFF, as the Implementation Studio v2 namespace. Its handlers proxy to Matrix's `/api/v1` (`cullinan/apps/studio/app/api/v2/projects/update/route.js`).
  - So product generations are split in the BFF, not in the backend.
- **OpenAPI.** Only Matrix has a spec: hand-written OpenAPI 3.1, 6,676 lines (`apps/matrix/openapi.yaml`). Its guide makes updating the spec part of finishing any endpoint change (`apps/matrix/CLAUDE.md:31-40`), but nothing generates or tests it.
- **Shared types and codegen: none.**
  - Cullinan is JavaScript, and its Matrix client is written by hand across 26 modules (`cullinan/apps/studio/lib/server/matrix/index.js`).
  - Its route-to-backend maps are markdown files (`cullinan/apps/studio/app/api/CLAUDE.md`, `routes-*.md`).
  - That's the CRM's unused `types/generated.ts` problem again (current-state.md §2.5).
- **For the CRM.** Pydantic request models with `extra="forbid"`, explicit response models, and one `Page[T]` envelope with a capped `limit`. Use typed filter parameters, not free JSON. Generate the TypeScript client from FastAPI's OpenAPI in CI, and fail on diff.

## 3. Auth, RBAC and multi-tenancy

- **Sign-in.** An email OTP. Cullinan's BFF gets the OTP and the JWT from a separate auth API, Heimdall (`cullinan/apps/studio/lib/server/heimdall.js:1-20`), and Spyder has its own OTP flow too (`apps/spyder/CLAUDE.md`, "Authentication"). The browser never holds the token: the BFF keeps it in an httpOnly `beaconSession` cookie (`cullinan/apps/studio/lib/server/heimdall.js:215-223`).
- **Sessions.** The JWT's `jti` is an `AuthSession` id. Every request loads the session (`loggedOutAt: null`), the user and the role, so logout revokes at once (`apps/spyder/src/repository/auth/index.js:30-50,81-139`).
  - The costs are a one-year token (`:17-24`) and a DB write on every request to bump `lastActiveAt` (`:109-111`).
- **Permission model.** A nested boolean tree; the `ALL`, `ADMIN`, `USER` and `NO_ACCESS` sets are derived from it (`apps/spyder/src/constants/CLAUDE.md:9-24`).
  - `@PermissionsCheck('a.b.c')` resolves the path with `_.get` (`apps/spyder/src/decorators/permissions.js:17-52`).
  - An array means any-of. `[section, 'crud']` maps `:id === 'new'` to create, and `body.status === 'deleted'` needs the delete leaf.
  - Custom roles are merged with the defaults, so newly added keys always exist (`apps/spyder/src/repository/auth/index.js:117-127`).
- **Coverage is opt-in.** In Spyder's `components/`, 214 `@PermissionsCheck` decorators cover 478 `@ControllerMethod` handlers, and 39 of 84 controller files have none.
  - Auth middleware is passed route by route (`apps/spyder/src/components/client/core/router.js:76-100`), so coverage depends on every route remembering to add it.
- **Hard-coded gates.** Super-admin means four hard-coded emails (`apps/spyder/src/repository/auth/index.js:11`). Internal staff means an email-domain list that's kept in sync with Cullinan by hand (`apps/spyder/src/middleware/requireInternalStaff.js:3-6`).
- **Tenancy.** The org is looked up from the user on every request: `Org.findOne({userId, mode})` in `apps/spyder/src/middleware/extractOrgId.js:6-9` and `apps/spyder/src/decorators/client.js:31-60`.
  - Putting `orgId` in every query is a convention (`apps/spyder/src/components/CLAUDE.md:197-202`); no plugin or query hook enforces it.
  - Matrix resolves org and user by calling Spyder's `/orgByToken` on every request (`apps/matrix/src/middleware/auth.js:15-50`).
- **Service-to-service.** All services share one service token. Its weaknesses are shared privately with the Studio owners.
  - The org comes from the route's `:orgId` (`apps/matrix/src/middleware/serviceAuth.js:30-60`).
  - Blackbox's `allowedServices` claim check is the better variant (`apps/blackbox/src/middleware/internalAuth.js:12-32`).
  - External API callers send `X-Api-Key` + `X-Api-Secret` (`apps/spyder/src/middleware/apiAuth.js`).
- **For the CRM.**
  - Keep open in-team access: no tenant column and no per-record rules.
  - Use two roles, admin and member, as FastAPI dependencies; only settings, integrations and danger-zone actions need admin.
  - Every router requires auth unless it's on an explicit public list (login, webhooks, health).
  - Keep a server-side session table behind an httpOnly, SameSite=Lax cookie, with a 7–30 day sliding expiry and last-seen writes at most every few minutes.

## 4. DB access and migrations

- **Access.** Mongoose 6 with async/await. The connection helper sets `autoCreate: true`, so collections and indexes are built at boot (`packages/lib/src/mongo.js:5-53`, `:31`).
- **Transactions.** Close to unused: there's one `session.withTransaction`, in branch promotion (`apps/spyder/src/components/client/core/branches/service.js:854-856`). The exported `@RunInTransaction` decorator calls `db.sequelize.transaction`, which is dead code from another stack (`apps/spyder/src/decorators/runInTransaction.js:7`).
- **Concurrency.** 40 of Spyder's 78 schema files set `optimisticConcurrency: true`. Clients send `__v`, and a conflict returns a 409 (`apps/spyder/src/middleware/errorHandler.js:10-16`).
- **History.** `VersionPlugin`, used on 41 schemas, writes a full snapshot, the modified paths and the actor to `<model>_versions` on every real change (`apps/spyder/src/models/plugins/versionPlugin.js:55-93`).
  - It skips no-op saves (`:155-185`), keeps the last 1,000 versions (`:84-92`) and supports restore (`:322-384`).
  - But it writes in a post-save hook outside any transaction, only logs its errors (`:187-196`), and its snapshots include secrets (§11).
- **Uniqueness as idempotency.** Partial unique indexes back it:
  - meetings are unique on `{externalId, source, orgId}` (`apps/spyder/src/models/schema/meetInfo.js:105-108`);
  - an org can have one live vault key per name (`apps/spyder/src/models/schema/credentialVault.js:52-58`). The comment there says the index "closes the race a check-then-insert alone can't";
  - the webhook ledger's `dedupKey` is unique (`apps/blackbox/src/models/schema/events.js:21-23`);
  - trigger names are unique per org (`apps/spyder/src/models/schema/trigger.js:72`).
- **Other habits.** Soft delete sets `status = 'deleted'`, and reads filter `$ne: 'deleted'` (`apps/spyder/src/components/CLAUDE.md:204-213`). Cache invalidation hides in model post-hooks: Spyder's schemas have 53 `.post(` hooks, for example `apps/spyder/src/models/schema/integration.js:35-41`.
- **Migrations.** No framework and no ledger: five ad-hoc, idempotent scripts, run by hand (`apps/spyder/src/migrations/`; run instructions at `apps/spyder/src/migrations/branchUniqueIndex.js:15`).
  - That script drops the old unique index before creating its replacement (`:48-66`), which leaves a window with no constraint.
  - Nothing checks migrations in CI.
- **For the CRM.**
  - Keep Alembic. Add a `version_id_col` on the aggregates people edit (deal, account, contact), returning 409.
  - Put a unique constraint on every external id: `(source, external_id)` on activities, calls and meetings.
  - Write an `entity_history` row (JSONB snapshot, changed fields, actor) in the same transaction.
  - Migrations follow expand/contract, with `CREATE INDEX CONCURRENTLY` in autocommit blocks; build the new unique index before dropping the old one.
  - CI runs `alembic upgrade head` on an empty Postgres, then `alembic check`.

## 5. Background jobs, events and webhooks

- **Process roles.** One image runs as `server`, `worker`, `unifiedSync` or `job` (with `JOB_NAME`), switched on `POD_TYPE` (`apps/spyder/src/index.js:57-73`). Helm sets the variable (`infra/beacon/templates/_helpers.tpl:855-861`, `infra/beacon/templates/spyder/worker.yaml:12`).
- **Queue (`packages/envelope`).** It uses publisher confirms (`packages/envelope/src/envelope/rabbitmq/envelope.ts:76`), manual ack, and prefetch 10, or 1 for FIFO queues (`:113-114`).
  - Routing is app-level by message `type`, with an OTel span per message (`packages/envelope/src/postoffice/postOffice.ts:96-133`).
  - Failures are republished with `x-retry-count` up to 5 times, then moved to `<queue>.dlq` (`envelope.ts:178-195`).
  - Retries are immediate, with no backoff. Bao's own design doc calls that actively wrong for side-effectful work (`docs/blackbox-connectors-events-design.md:370-388`).
- **Schedules.** In-process crons are gated by `CRONS_ENABLED` (`apps/spyder/src/crons/index.js`).
  - k8s CronJobs set `concurrencyPolicy: Forbid`, `startingDeadlineSeconds`, `activeDeadlineSeconds` and `backoffLimit: 1` (`infra/beacon/templates/spyder/diffSyncJob.yaml:19-32`).
  - Copilot's always-on scheduler pod ticks every 30 s (`apps/copilot/src/jobs/scheduler.js:10-48`). Each firing gets an audit row with a stable `dispatchId` and an `attempt` number, kept for 90 days (`apps/copilot/src/models/schema/schedulerAuditLog.js:4-12,125`).
- **Long work (Spyder).** The request saves a `BulkTask` row, then spawns a k8s Job that runs the same image with `TASK_ID` (`apps/spyder/src/components/client/core/bulkTask/handlers/BaseHandler.js:124-224`). The task tracks status, progress and artifacts (`:230-245`).
  - The DB write and the Job creation aren't atomic, and there's no outbox.
- **Long work (Matrix's port).** `apps/matrix/src/components/bulkTask/handlers/BaseHandler.js` adds:
  - per-item rows with `attempts`, capped at 3 (`:376-393`);
  - stale-lease reclaim based on heartbeats (`:52-54,403-422`);
  - step tracking, bucketed task logs and a task heartbeat;
  - a rule that a task fails only if every item failed (`:434-437`);
  - deliberately no k8s `backoffLimit`, so a retry never reruns the whole batch (`:75-79`).
- **Durable engines.** `@bao/workflow-engine` splits a run in two (`packages/workflow-engine/src/engine/WorkflowEngine.ts:97-142`):
  - `prepareStart` validates and persists, and is safe to call in a request;
  - `drive()` runs in a worker that holds a lease, heartbeats and fences itself, with a reaper for dead runs.
  - `@bao/scheduler` adds claim, dispatch, retry and reap on attempt records (`packages/scheduler/src/engine/Scheduler.ts:81-114`).
- **Webhooks, new design (Blackbox).** The ingest consumer, `apps/blackbox/src/components/events/consumer.js`, runs five steps:
  1. verify the signature (`:71-112`);
  2. insert a ledger row under a unique `dedupKey`; a duplicate is a no-op (`:119-141`);
  3. normalize, then match triggers with a fixed operator set and no user regex;
  4. enforce a per-trigger `maxRunsPerHour` loop guard (`:55-65`);
  5. publish the dispatch (`:246-254`).
- **The rest of the design.** The raw payload is kept with a 30-day TTL (`apps/blackbox/src/models/schema/events.js:24,37-38`). Ingress verifies, answers handshakes and publishes; ingest is idempotent; and the dispatch worker acks regardless, then republishes with `retryAt` (`docs/blackbox-connectors-events-design.md:320-389`).
- **Webhooks, status.** The dispatch worker and subscription renewal are TODO stubs (`consumer.js:268-299`), and this checkout has no Spyder publisher for `connector.event.raw`.
  - A crash between saving the "matched" row and publishing loses the dispatch, because the redelivery is dropped as a duplicate (`:119-141,246-254`).
- **Change streams.** `unifiedSync` watches four collections with no resume token, so events that arrive during a restart are lost (`apps/spyder/src/components/sync/index.js:38-51`).
- **For the CRM.** Keep Celery, and add:
  - `job_runs` and `job_items` tables: status, attempts, `heartbeat_at`, error and steps;
  - idempotent tasks with `acks_late` and exponential backoff, and a `dead` status once retries run out;
  - an `outbox` table written in the same transaction and relayed by beat;
  - a `webhook_events` ledger: unique `(provider, dedup_key)`, raw JSONB and a status, purged after 30–90 days;
  - `report_runs` with a unique `(report_id, scheduled_for)`. Today that claim lives in a JSON blob (current-state.md §2.3).

## 6. Integrations and connectors

- **First generation (Spyder).** `BaseProvider` declares a static `providerName`, `category`, `credentialKeys`, yup `schema` and `uiSchema`, and providers sit in a registry by category (`apps/spyder/src/components/integrations/base.js:5-21`, `apps/spyder/src/components/integrations/providers/index.js:12-38`).
  - Credentials aren't encrypted in this first generation. Bao's own vault schema calls that a known inconsistency, not a pattern to copy (`apps/spyder/src/models/schema/credentialVault.js:9-12`).
  - Bao's own vault schema calls that "a known, separate inconsistency, not a pattern to copy" (`apps/spyder/src/models/schema/credentialVault.js:9-12`).
- **Second generation (Blackbox).** About 800 YAML definitions live in `apps/blackbox/connectors/`, including `aircall.yaml`, `instantly.yaml`, `fireflies.yaml`, `tldv.yaml`, `gmail.yaml`, `google_calendar.yaml`, `google_drive.yaml`, `clickup.yaml` and `openai.yaml`.
  - `auth` is either basic auth with a computed header (`apps/blackbox/connectors/aircall.yaml:9-16`) or OAuth2 with scopes, a revoke URL and a test call (`apps/blackbox/connectors/google_calendar.yaml:9-27`).
  - `tools` have JSON-schema arguments and an HTTP `execute` block.
  - `connectors:validate` checks every file offline (`apps/blackbox/src/scripts/connectors/validate.js:1-8`). `connectors:push` writes them to the DB with stable tool `_id`s (`apps/blackbox/src/scripts/connectors/push.js:1-14`).
- **OAuth.** `OAuth2Strategy` (`apps/blackbox/src/components/apps/auth/oauth2Strategy.js`) handles the token lifecycle:
  - per-provider normalizers, plus Google's `access_type=offline&prompt=consent` (`:38-98`); tokens count as expired 60 s early (`:29`);
  - refresh runs under a per-connector lock, a conditional `findOneAndUpdate` on `refreshLockUntil`, and waiting callers reload the token the winner persisted (`:374-428`);
  - the old refresh token is kept when the provider omits one (`:322-345`);
  - a job refreshes tokens that expire within 10 minutes, with one try/catch per connector (`apps/blackbox/src/jobs/refreshOAuthTokens.js:7-89`);
  - `invalid_grant` marks `needs_reauth`; transient failures mark `degraded` until the fifth (`apps/blackbox/src/components/apps/base.js:463-477`).
- **Bookkeeping.** Non-secret fields (`tokenExpiresAt`, `health`, `refreshFailures`, `lastError`) sit beside the encrypted blob and are indexed for the refresh job (`apps/blackbox/src/models/schema/connectors.js:4-20,126-127`).
  - The OAuth `state` is encrypted JSON with a 10-minute expiry that carries the PKCE verifier (`apps/blackbox/src/components/oauthFlow/service.js:27-50,192-203`).
- **Secrets.** Each credential key is encrypted separately (`apps/blackbox/src/components/apps/base.js:263-300`).
  - The cipher has no authentication tag and no key ID. Details are shared privately.
  - The credential vault holds org-scoped named secrets and is write-only: listing returns key names only (`apps/spyder/src/models/schema/credentialVault.js:5-20`).
- **SSRF guard.** It resolves the host, rejects private, loopback, link-local (metadata) and CGNAT ranges, and fails closed when DNS fails (`apps/blackbox/src/components/apps/runtimes/ssrf.js:7-60`).
- **For the CRM.**
  - One `integration_connections` table: provider, owner user, encrypted credentials with a key id, and plaintext `expires_at`, `health` and `last_error`.
  - Refresh under `SELECT … FOR UPDATE SKIP LOCKED` or a conditional `UPDATE … RETURNING`.
  - A beat job refreshes tokens near expiry, and the UI shows a "reconnect Google" banner on `needs_reauth`.
  - Keep typed per-provider modules behind a small common interface. The YAML catalogue solves an agent-tools problem the CRM doesn't have.

## 7. Config and secrets handling

- **App config.** One module reads `process.env` into a nested object, merges a base with a per-env overlay of non-secret ids, and freezes the result (`apps/spyder/src/config/env.js:5,222`, `apps/spyder/src/config/index.js:3`). Nothing validates it, so a missing variable is just `undefined` at runtime.
- **Python service.** It parses ints safely (`apps/llm_guardrail/llm_guardrail/config.py:12-20`), but it fails open when its API key isn't configured.
  - That's the same fail-open shape as the CRM's `REQUIRE_WEBHOOK_SECRETS=false` (current-state.md §2.4).
- **Secrets to pods.** Each service gets a k8s Secret rendered from Helm values, with defaults such as other services' hosts filled in (`infra/beacon/templates/spyder/secret.yaml:13-40`).
  - It's mounted with `envFrom` (`infra/beacon/templates/_helpers.tpl:849-853`), and a `checksum/secret` annotation rolls the pods when it changes (`_helpers.tpl:743-744`).
- **Values in git.** The per-env overlays under `infra/values/` are fully sops-encrypted with AWS KMS (`.sops.yaml:1-33`). helm-secrets reads them through `secrets://`, and Make targets decrypt, edit and encrypt them (`infra/Makefile:14-17,63-70`).
- **Self-reported debt.** Bao's infra notes list secrets that still live in chart defaults and image build inputs. Details are shared privately.
- **For the CRM.**
  - pydantic-settings with an `ENV` enum and required secrets that have no defaults, so staging and prod refuse to start without the webhook secrets or the token key.
  - Keep secrets in sops overlays keyed to Azure Key Vault, or mount them with the Key Vault CSI driver.
  - Add `checksum/secret`, and never bake `.env` files into images.

## 8. Testing

- **Tooling and layout.** Jest everywhere: babel-jest for the JavaScript apps and ts-jest for the packages. Tests sit in `__tests__/` next to the code (`apps/spyder/jest.config.js`), and Matrix also uses `*.unit.test.js` and `*.integration.test.js` names.
  - Test file counts: Matrix 44, Copilot 33, `workflow-engine` 29, Blackbox 26, Spyder 23, `scheduler` 9.
- **DB strategy: none.** Even the "integration" suites mock `models` with stateful in-memory stand-ins:
  - `apps/spyder/src/components/client/core/branches/__tests__/lifecycle.integration.test.js:1-11`;
  - `apps/matrix/src/components/bulkTask/__tests__/bulkTask.integration.test.js:1-9`, whose header says "No DB, hermetic".
  - No manifest pulls in mongodb-memory-server, testcontainers, supertest or nock.
- **What that hides.** `markAuthRefreshSuccess` sets `health: 'healthy'` (`apps/blackbox/src/components/apps/base.js:447`), but the schema's enum is `ok`, `degraded`, `needs_reauth` and `error` (`apps/blackbox/src/models/schema/connectors.js:15`).
  - The unit test asserts `'healthy'` against a mocked model (`apps/blackbox/src/__tests__/base.connector.test.js:2-9,384`). A real save would likely be rejected right after a successful token refresh, and the test can't see it.
  - `lastRefreshError` (`base.js:475`) isn't a schema field either, so it's silently dropped.
  - The CRM's DB-free tests carry the same risk (current-state.md §2.6).
- **Good habits.**
  - Wrong-org cases are asserted (`bulkTask.integration.test.js:1-5`).
  - Webhook verifiers are tested with real crypto (`apps/blackbox/src/__tests__/events.verifiers.test.js:78-152`).
  - The engines are storage-agnostic, so in-memory reference stores double as fakes (`packages/scheduler/src/store/InMemoryAttemptStore.ts:1-25`), with recording and failing dispatchers as test doubles (`packages/scheduler/src/engine/__tests__/testUtils.ts`).
  - Shared packages compile under `strict` and `noUncheckedIndexedAccess` (`packages/typescript-config/base.json`).
- **Third-party mocks.** Whole modules are replaced with `jest.mock`, for example the OAuth strategy and the encryptor (`apps/blackbox/src/__tests__/base.connector.test.js:18-25`). There are no factories beyond small per-file helpers.
- **CI gates: none in this repo.** There are no workflow files and no hooks. The connector validator says it's meant for CI, but nothing runs it.
- **For the CRM.**
  - pytest against a real Postgres (a CI service container or testcontainers), with a transaction rolled back after each test.
  - factory-boy or polyfactory for test data, and respx or VCR cassettes for HTTP.
  - Webhook contract tests that replay recorded provider payloads with real signatures, and fakes behind each provider-client port.
  - CI gates: ruff, mypy, pytest, Alembic upgrade and check, OpenAPI client drift, vitest, and a Playwright smoke test.

## 9. Observability

- **Logs.** With `LOG_FORMAT=json`, each event is one JSON line (`packages/lib/src/logger.js:5-9,22-110`) carrying:
  - the service name and `file:line`;
  - a serialized error with message, stack and cause, safe against circular references and size-capped;
  - `trace_id` and `span_id` from the active span.
  - There's no request-id middleware; correlation runs on trace ids.
- **Tracing.** The OTel SDK must be the first import (`apps/spyder/src/index.js:1-2`, `packages/lib/src/tracing/register.js:1-20`).
  - Auto-instrumentation is on, except for `fs`. The SDK samples everything, and the collector does tail sampling (`register.js:56-77`).
  - Spans are flushed on exit and on SIGTERM, so short-lived jobs keep their traces (`:22-42`).
  - Queue consumers join the producer's trace (`packages/envelope/src/postoffice/postOffice.ts:107-133`).
- **Metrics.** prom-client RED metrics are labelled by route template, not raw path (`packages/lib/src/metrics/index.js:25-60`). Jobs push duration, success and last-success gauges to a Pushgateway (`:88-151`).
  - `/healthz` is served before auth and metrics (`packages/lib/src/health.js`, `apps/spyder/src/app.js:22-28`).
  - The monitoring chart bundles kube-prometheus-stack, Tempo, Alloy, the OTel Collector and Pushgateway (`infra/monitoring/charts/`), with dashboards for RED, cronjobs, jobs and logs (`infra/monitoring/dashboards/`).
- **Error reporting.** No manifest includes a Sentry-style SDK. Errors exist only as log lines and span statuses.
- **Audit.** Entity history comes from `VersionPlugin` (§4), and scheduled firings get audit rows (§5).
  - `ExternalApiLog` stores the endpoint and the request and response bodies of API-key traffic for 90 days (`apps/spyder/src/middleware/logRequest.js:3-31`, `apps/spyder/src/models/schema/externalApiLog.js:38`).
  - Inbound integration calls go to `IntegrationsLog` (`apps/spyder/src/middleware/integrationLogger.js`), and branches keep an `auditLog[]` (`apps/spyder/src/components/client/core/branches/service.js:790`).
- **For the CRM.**
  - structlog JSON with trace ids, and OTel for FastAPI, SQLAlchemy, Celery and httpx.
  - RED metrics by route template, and a `job_last_success_timestamp` per beat job with alerts.
  - Add Sentry, which Bao lacks, and keep history and audit rows in Postgres.

## 10. Deploy

- **Image.** One multi-stage `Dockerfile` serves every app (`Dockerfile:1-26`). `ARG APP` picks the app, `turbo prune --scope=$APP --docker` cuts the workspace down to it so installs cache well, and only production dependencies are kept.
  - The runtime is Alpine (`:28`), running `CMD node apps/$APP/dist/index.js` (`:107`).
  - Gaps: there's no `USER`, so containers run as root unless the chart's pod security is on; `TZ=Asia/Kolkata` is baked in (`:103`); and pandoc is downloaded at build time with no checksum (`:80-94`).
  - The Python image does better, with a non-root user and a `HEALTHCHECK` (`Dockerfile.python:73-89`).
- **Chart.** One umbrella chart with optional Bitnami subcharts (`infra/beacon/Chart.yaml`). Every Deployment goes through one helper (`infra/beacon/templates/_helpers.tpl:689-940`), which provides:
  - HTTP probes on `/healthz` and a `checksum/secret` annotation;
  - `preStop: sleep 15` with a 60 s grace period;
  - an opt-in restricted securityContext (`:766-791`), priority classes and topology spread.
  - The helper refactor removed 1,111 lines (`infra/docs/PROGRESS.md:15`).
- **Scaling and spawned pods.** PDBs cover the multi-replica workloads (`infra/beacon/templates/pdbs.yaml:1-12`). Autoscaling is HPA, or KEDA on CPU, memory, cron or RabbitMQ queue length (`_helpers.tpl:1103-1197`).
  - Pods the app spawns get the server's exact image through a `DOCKER_IMAGE` env var (`infra/beacon/templates/spyder/server.yaml:34`, `apps/spyder/src/components/client/core/bulkTask/handlers/BaseHandler.js:146`).
- **Environments.** Overlays per cluster and per customer live under `infra/values/`: staging, beacon-us, beacon-in, greythr, greythr-gcp, iu, beeline, hero and custom. They target AWS or GCP (`infra/beacon/templates/spyder/server.yaml:3-17`).
- **Procedure.** `make render` (no cluster contact), then `make diff` (helm-diff against live), then `make upgrade` (`infra/Makefile`).
  - `OVERLAY`, `NAMESPACE` and `CONTEXT` are required and have no defaults, so a typo or a stale shell variable can't send an overlay to the wrong cluster (`:1-12,54-60`).
  - Helm keeps 20 revisions, and there are `rollback` and `status` targets (`:26,79-89`).
- **CI/CD.** None in the repo. Deploys are operator-run Make targets, and nothing in the repo scripts the image build or push.
- **Self-reported debt.** Bao's infra notes list secrets that still live in chart defaults and image build inputs. Details are shared privately.
  - wildcard RBAC for the app service accounts that create Jobs (`infra/beacon/templates/spyder/role.yaml:10-13`);
  - no NetworkPolicy, and pod security off by default;
  - Bitnami subcharts still on `bitnamilegacy` images, the same problem the CRM has (current-state.md §2.7).
- **For the CRM.**
  - One chart, with staging and prod overlays encrypted in git, and a Makefile with required vars that runs `diff` before `upgrade`.
  - Immutable git-SHA tags in ACR. CI builds and pushes, deploys staging automatically, and gates prod on manual approval.
  - Probes, a PDB for two API replicas, preStop, a non-root user and `TZ=UTC`.

## 11. What NOT to copy

### Complexity a 23-user internal CRM doesn't need

- **Services and stores.** Bao runs 11 apps on MongoDB, Redis, RabbitMQ, Elasticsearch, Qdrant, MySQL and Neo4j (`infra/beacon/Chart.yaml`, `apps/spyder/package.json`). The CRM needs one FastAPI app with Celery, Postgres and Redis, plus Qdrant only if search needs it.
- **Tenancy machinery.** `orgId` in every query, branch copy-on-write staging (`apps/spyder/CLAUDE.md`, "Branching"; `packages/lib/src/branch.js`), and live and sandbox org modes (`apps/spyder/src/decorators/client.js:31-60`).
- **Access control.** A permission tree with over 100 leaves and custom roles per org (`apps/spyder/src/constants/CLAUDE.md:27-111`), and per-org bring-your-own OAuth apps (`apps/blackbox/src/components/apps/auth/oauth2Strategy.js:108-131`).
- **Job machinery.** A k8s Job per task, with RBAC that lets app pods create Jobs. The scheduler, workflow and orchestrator engines, with leases, fencing and reapers; the scheduler engine alone is 826 lines (`packages/scheduler/src/engine/Scheduler.ts`).
- **Other surfaces.** The 800-file connector catalogue and its parity harness, the AI gateway with budgets and guardrails, the datalake and Trino, multi-cloud and multi-customer overlays, KEDA and priority classes.

### Security weak spots

The read turned up several security weaknesses in Bao: webhook authentication, routes without auth, tenant scoping and secrets handling. They're written up privately for the Studio owners and deliberately not committed here. The CRM's lessons are already in the tables above:
- provider-native webhook verification that fails closed;
- auth on every router by default;
- typed filters instead of raw JSON;
- credentials never copied into history;
- authenticated encryption with key IDs.

### Reliability and process weak spots

- **No outbox.** DB writes are followed by side effects that can fail on their own:
  - Job creation (`apps/spyder/src/components/client/core/bulkTask/handlers/BaseHandler.js:201-224`);
  - external cron calls made before the save (`apps/spyder/src/components/client/core/triggers/service.js:114-125,157-168`);
  - the dispatch publish (§5).
- **Retries, background work and dead code.**
  - Queue retries requeue immediately.
  - Fire-and-forget promises go through `runInBackground` (`packages/lib/src/worker/inBackground.js`).
  - Change streams have no resume token.
  - `packages/lib/src/worker/deadline.js:15` calls `.reject()` on a promise. It's unused, so the bug is latent.
- **Process.** No CI gates, DB-free tests, drifting docs, 1.9k-line god files, no inbound rate limiting and no error tracker.
- **Settled decision.** None of this changes the owner's choice of open in-team access for the CRM. Bao's RBAC exists because it's multi-tenant SaaS.
