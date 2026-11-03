# Partnerships workspace (spec section 46): hand-over

Branch `claude/partnerships-ac566f`. Written 3 Nov 2026 for the session that carries on from here. No secret values are in this file.

## The brief
Rakesh (CEO) owns every decision. The coordinator "CRM Agent" session (`local_1fadb2ec-c38e-4bf3-ba41-4854555aae7e`) merges, runs the full suites and hands commits to the deploy session. Claude Agent (a separate agent) builds the Agent Studio side and keeps the handoff doc.

Build the Partnerships workspace: the sales flow (sourcing, accounts, prospects, pipeline, My day, outreach, analytics) mirrored for partners. It is visible to admins and the people given `partner_workspace`.

- Main spec, Google Doc `14cjEdNMwKZMCA80PSHdEmNyjn_YO9OZBH3Z4gLRpBRk`. Read changelog `[v4.12]` to `[v4.14]`, then all of section 46. 46.16 holds Rakesh's answers.
- Handoff doc `1Zgvf9hVEJ0ymXwKBuMh9EylWetDsq_R9caDBzrlpQR4`, tab `t.0`: Claude's entries of 2 Nov 20:05, 20:15, 20:30, 20:45 PST. The Agent Studio IDs are also in the 46.12 table. Both docs read back huge; save the JSON to a file and parse it with a script. Don't edit the handoff doc.
- 46.17 migration template (Google Sheet `10rstafeX-RjfurUzICCKlFGfk7TnFjzKBDIfZQTW-ag`). Tabs: Partners, Contacts, Deals, Activities, Partner-sourced sales deals, Options.

Repo rules (`AGENTS.md`): `gtm/` files at most 400 lines, `.tsx` at most 300, Orval client regenerated after API changes (node 22), a test for every rule. Rakesh's standing rules: generic rules never per account; a person's decisions stay; What's new and a simulation per role in the same release; screenshots with every verdict and a local view with production's mix of rows; removed means moved (nothing in sales disappears without a home).

## Production rules (do not break)
- No push to `main`. Pushing this branch is fine.
- No deploy, no Helm, no pod changes. The coordinator and deploy session do those, only on Rakesh's word.
- No production writes. Read-only SELECTs only (kubectl exec into `gtm-postgresql-0` in `gtm-prod`, `SET default_transaction_read_only = on`). That includes the 46.11 move tool's `--apply`: it runs only on Rakesh's word, after the deploy.
- No credits spent. No Studio test run without Rakesh's GO.
- No View as on production; use your own browser tab.

## Design (approach A: one codebase, a workspace dimension)
`gtm/platform/workspace.py` is the core. Read its docstring first.
- Pages under `/partners/` send `X-Workspace: partner`. A middleware on the one app (both `/api/v1` and `/api/v2`) answers 403 unless the person holds `partner_workspace`, and 400 for any other value. No header means Sales, so nothing changes for anyone who never sends it.
- Scoped tables are in `SCOPED_TABLES` (only `deals` so far). A `do_orm_execute` listener adds `with_loader_criteria` for every mapped class over a scoped table (gtm `DealRecord` and legacy `Deal`).
- A Core read of a scoped table uses `workspace.table("deals", ...)` (a `ScopedTable` that compiles to a same-named subquery of only the current workspace's rows, bound at run time). A plain `table("deals")` fails `tests/gtm/test_gtm_workspace_coverage.py`.
- Raw SQL on a scoped table is not scoped. Every such statement is listed in that test with why it is right; a new one fails until it is filtered by workspace and listed.
- New rows take the session's workspace (`before_flush`). Jobs are Sales unless they call `workspace.scope(session, "partner")`. An ORM read that must see both passes `**workspace.ALL_WORKSPACES`.
- `/api/v2/me` never carries the header, so a `/partners/` page can send someone without the permission back to Sales.
- A run queued from a partner request must use a `partner.*` slot or a shared one (`events.participation`, `intent.event_page_finder`, `prospecting.fix`), else 403 (`before_insert` on `studio_run_log`).
- Partner stage ids start `p_`, kept in `workspace_settings.partner_stage_settings` and `partner_funnel_config` (defaults in `gtm/modules/deals/partner_stages.py`). Both apps' stage readers follow the workspace. One `deal/stage_rules` picklist serves both; `partner_stages.own_rules` gives each workspace only its own stages' rules.
- A partner deal never takes or writes the sales account's AE or SDR (`owners.missing`, `sdr_reassignment.deal_owner_to_account`).
- Frontend: `src/shared/session/workspace.ts` (path rules, "working in" store), `src/app/workspaceRoutes.tsx` (`SalesPage`, `PartnerPage`, `HomeRedirect`), `src/app/shell/WorkspaceSwitcher.tsx`, `PARTNER_NAV` in `nav.ts`. Links written for Sales (`/deals/1`) followed inside Partnerships open the partner version. The switcher saves preference `workspace.last`; the server's `home_workspace` reads it.

## Step plan and where it stands
1. **Foundation and partner pipeline: DONE** (below).
2. **Partner accounts** (next, migration 251+): `company_workspace` table (company_id, workspace, ae_id, sdr_id, status, status_reason, tier, motion, partner_types, source, platforms, practice, intent fields; unique per company and workspace). A company is partner-only when it has a partner row, no sales AE or SDR and no sales deal (worked out, not a flag). Sales lists, search and counts leave partner-only companies out; domain lookups still see every company because of the unique lower(domain) index. Partner Accounts list and record are the accounts module in the partner workspace (`owner_column` already varies by view for marketing; follow that). "Also a sales account: AE <name>, deal <stage>" line, read with `ALL_WORKSPACES`. `deals.source_partner_company_id` and `partner_role` (sourced, influenced, co_sell). 45.5 inside each workspace. Tags (46.4a): picklists under entity `partner` (partner_type seeded Hyperscaler, GSI, BSI, ISV, Solution partner; source; platforms; motion; tier), editable by anyone with `partner_workspace` in Settings > Fields & options > Partnerships.
3. **Sourcing to backlog to prospecting**: seed the `partner.*` slots with the 46.12 IDs in a Partnerships group in Settings > Agents & Workflows (Rakesh pastes the four webhook URLs); route results by run slot into the partner workspace (routing is by `studio_run_log.job_slot` in `gtm/modules/sourcing/runs.py::finish`, not by workflow name; Claude confirms partner results carry `crm_run_id`); partner review card shows `partner_types`, `platforms`, `practice`; `cross_routed` rows go into the sales queue; backlog assign writes `company_workspace`; Annie (Account Research) and Avinash (Marketing inbound) can route an account or MQL straight to Partnerships (Rakesh's words); gate Partner sourcing's API on `partner_workspace` too.
4. **Prospects, outreach, Review & send, My day, meetings, tasks, alerts**: `workspace` on campaigns, drafts, tasks, meetings, notifications; global outreach suppression; partner drafter, reply agent, deal assistant with the partner library tab (Beacon Sales Library sheet `1JVLOOLbXgK36Wbmj1qtQ-fqly0skjOzbid3d2V9iVR8`, tab not added yet); workspace-aware mail and calendar matching; a Partnerships tab in Day review.
5. **Analytics, Plan, Zippy per workspace**: partner metrics; the $1.18M team target (Nov 2026 to Jul 2027), team number only (see e).
6. **46.17 importer** (Settings > Migration, Partnerships, dry run then Import), **46.11 move tool** (`gtm/tools/`, dry run by default, per-deal owner and SDR arguments, `--apply` only on Rakesh's word after deploy; modelled on `gtm/tools/deal_owner_cleanup.py`), and the remaining 46.14 simulations.

## Commits on the branch (oldest first)
- `54b1a948` Step 1: the workspace, `partner_workspace` permission, switcher, partner pipeline and stages, per-workspace Settings > Pipeline, scoping in both apps, What's new and the `partner-workspace` simulation. Migration 240 (now renamed 250).
- `b2480bd6` The two pipelines share one stage rules list without changing Sales; a new sales stage never takes a `p_` id.
- `6dc70b88` Merge of origin/main (`a52e803b`, migrations 234 and 235).
- The commits after the merge (see `git log`): admins hold the permission by role; opening rule; 45.5 guard for partner deals; `workspace.table` replaces the query rewriting (faster); coverage test; analytics rules scoped per workspace; raw-SQL filter in `knowledge_reads.py`; migration renamed 250.

## Migrations
- **250** `250_partner_workspace.py`, revises 235 (the coordinator re-points `down_revision` at Enhancements' last migration when merging; MEDDPICC deploys with 236, Enhancements uses 237 to 249). It adds `deals.workspace` (not null, default `sales`, indexed), `workspace_settings.partner_stage_settings` and `partner_funnel_config`, appends five partner stage rules to the saved `deal/stage_rules` picklist (idempotent), grants `partner_workspace` to shahruk@, anand@, rakesh@ and john@beacon.li (ON CONFLICT DO NOTHING), and inserts release `v4.14-partners`. Checked: up, down and up again.
- Number later ones from 251.

## Rakesh's answers (via the coordinator, 3 Nov)
- a) Admins hold `partner_workspace` by role: admin and superadmin (Annie, Avinash, Maithili, Shahrukh, Anandraj, Sarthak). Others can be granted it in Roles & permissions. Annie needs it because she marks sourcing accounts as partner deals during Account Research; Avinash (marketing) needs it to route MQLs to Partnerships from Marketing inbound. That routing is step 3 work.
- b) The four grants are seeded by migration.
- c) Who opens where: Shahrukh and Anandraj open in Partnerships (people given it personally); Rakesh (ceo) and John (sales_head) open in Sales; admins who have it only by role (Annie, Avinash and the rest) open in Sales. After that each person's last choice is remembered. Code: `home_workspace` in `workspace.py`.
- d) 46.11: move Hitachi Vantara, Devsinc, IT Convergence, Utilitarian Labs, Mako IT Lab and TDSYNNEX. Owner and SDR come from Shahrukh and Anandraj, never the current sales people. Default: AE Shahrukh, SDR Anandraj on Devsinc, Mako IT Lab, Utilitarian Labs, IT Convergence and TDSYNNEX; AE Anandraj, SDR Shahrukh on Hitachi Vantara (he already owns it). Owner and SDR are per-deal arguments of the tool, so Rakesh can change them in the dry run. Map each stage to the nearest partner stage and keep the original as a stage note; keep history. Production today: Devsinc, IT Convergence, Mako IT Lab, TDSYNNEX and Utilitarian Labs are at `new_stage_18` (MQL); Hitachi Vantara is at `demo_scheduled`.
- e) $1.18M target: closed-won sales deals a partner sourced or co-sold, plus partner deals at Signed or later with a value. No per-person split: analytics shows the team target only, with no Shahrukh or Anandraj targets, until Rakesh says how to track them.
- f) Anyone with `partner_workspace` can edit the tag lists.
- Rakesh: "Normally partner source deal is closed by partnerships themselves", so a partner-sourced sales deal is not a conflict.

## Risk: assigning a partner-queue row writes the sales owner
`app/tasks/sourcing.py::sync_assignments` runs for any assigned `sourcing_accounts` row. It writes `companies.assigned_to_id` (the sales AE), cascades to contacts and calls `outreach_campaign.on_assigned` (sales outreach), whatever the row's section. Production check (read-only, 3 Nov 07:34 UTC): 14 partner rows, all `pending_review`, none assigned. The 05:00 PT daily run adds more.
Fix (done): `gtm/modules/sourcing/backlog.py::pending_assignments` leaves out `section = 'partner'`, so the tick never writes the sales owner, cascades to contacts, notifies or starts sales outreach for a partner row. The row stays `assigned` with `assign_synced_at` empty until step 3 writes the partner owner (`company_workspace`) and starts partner campaigns.
Test: `tests/gtm/test_gtm_partner_workspace.py::test_assigning_a_partner_queue_row_never_writes_the_sales_owner_or_starts_sales_outreach` (a sales row assigned beside it still syncs).

## 47.7 deferral
Spec 47.7 is not part of this build. (Not read in this session; check section 47 of the spec before step 2 and confirm with the coordinator what is deferred.)

## Test commands and gotchas
- This Mac has no backend Python. Run in a one-off container of the `gtm-tool-backend` image with the worktree mounted at `/app`, on network `gtm-tool_default`. `gtm` tests need `GTM_TEST_DATABASE_URL` pointing at the postgres server (the fixture creates and drops its own `gtm_test_*` database and runs `alembic upgrade head`). Clear provider keys (`CLAUDE_API_KEY`, `APOLLO_API_KEY`, `HUNTER_API_KEY`, `INSTANTLY_API_KEY`) so tests call no live provider. Example:
  `docker run --rm --network gtm-tool_default -v "$PWD":/app -w /app -e GTM_TEST_DATABASE_URL=postgresql+asyncpg://<user>:<password>@postgres:5432/postgres -e JWT_SECRET=gtm-test-signing-secret-of-at-least-32-bytes -e PYTHONDONTWRITEBYTECODE=1 -e CLAUDE_API_KEY= -e APOLLO_API_KEY= -e HUNTER_API_KEY= -e INSTANTLY_API_KEY= --entrypoint python gtm-tool-backend -m pytest tests/gtm/<file> -q -p no:cacheprovider` (take the DB user and password from the compose file; `pytest-xdist` is not installed).
- Full suites run on the gtm-vm machine now (Rakesh's wish), not here. Last full gtm run here: 2,760 passed, 0 failed, on the code just before the assign fix; the assign fix and its test were run with the backlog, migration, coverage and architecture suites (90 passed). The legacy suite (tests outside tests/gtm) passed 1,565 at `54b1a948` and was not re-run since.
- Scratch migrations: Alembic reads `SYNC_DATABASE_URL`, not `DATABASE_URL`. Set both, or a "scratch" check migrates the shared `beacon_crm`, which must stay at 229. Read `beacon_crm`'s `alembic_version` before and after.
- `ruff check .` runs in CI (repo config); import-order (I001) is not enforced as an error there, but unused imports are.
- Frontend: `frontend/node_modules` is missing in this worktree; symlink the one in `.claude/worktrees/outreach-check/frontend/node_modules` (git-excluded). node 22 (`PATH=/opt/homebrew/opt/node@22/bin:$PATH`): `npx tsc --noEmit -p .`, `npx eslint . --max-warnings 6`, `npx vitest run`, `node scripts/check-training.mjs`. After API changes: `python -m gtm.tools.export_openapi > frontend/src/shared/api/openapi.json`, then `npm run -s api:generate`.
- Local view: scratch database with a read-only copy of production rows (`users`, `deals`, the companies on them, partner `sourcing_accounts`, the stage rules picklist, `deal_stage_history`), a backend container on its own port with its own JWT secret and Redis db, and `npx vite --port <p>` with `VITE_API_URL`. Rows load with `session_replication_role = replica` because a trigger refuses companies without a sourcing batch. Mint local-only JWTs with that secret. Screenshots from step 1 are in the shared notes folder `partners-step1/`.
- The before/after comparison harness (every `/api/v2` GET as SDR, AE and admin against main vs the branch; timings) lived in the scratchpad; re-create it if needed. Result at last run: 152 routes, 456 calls, same status on all, same rows on 449; the 7 differences were intended (`/me`, `/access/permissions`, `/training`).
- Performance: with `workspace.table` the listener costs about 1 to 7 ms per request; end-to-end medians were within run-to-run noise (+/- 20%) on a shared database. Re-measure on a quiet machine if it matters.
- A test run that sits at 98% CPU for much longer than the usual 17 to 21 minutes was seen once (cause not found; a re-run was normal). Run with `-v --durations=15` to see which test stalls.

## What's left
Everything from step 2 on (see the plan), plus: the assign fix if not yet landed, a Partnerships tab in Day review, Partner sourcing API gate on `partner_workspace`, Annie/Avinash routing, What's new and a simulation per new way of working, and the training for partner Review & send, My day and sourcing review (46.14).

## Needs Rakesh's word / open
- The 46.17 template's example rows put Shahruk as both Owner and SDR, which 46.17 and 45.5 refuse.
- Partner collateral tab in the Beacon Sales Library sheet does not exist yet.
- The four webhook URLs for the `partner.*` slots are pasted by Rakesh.
