# Feature parity contract

**Owner's rule (2026-10-26):** every feature that exists today must exist after the rewrite. It may work differently, but it must be there. This file indexes that contract and lists the behaviour that has no screen of its own. The UI checklists it points to list every user-facing feature.

## How to use it

1. **Items.** Each item has a stable ID (`PRO-012`, `JOB-06`, …). Each prefix maps to a new module and a phase (table below).
2. **Before a module is built,** its owner confirms every item mapped to it and adds anything missing.
3. **During the module's pilot,** a pilot user ticks each item in the new UI.
   - If behaviour changes on purpose, append `— changed: <how>` to the item and get it approved in the pilot review.
   - An item can change, but it can't disappear.
4. **Legacy code for a module is deleted only after all its items are ticked.**
5. **Refresh the inventory before phase 1.** Re-run `python3 -I docs/rewrite/tools/api_inventory.py .` and re-inventory any page changed since `c044107`. Add new items here. The legacy freeze keeps that diff small.
6. **Dormant features count too.** That means code that is present but switched off, such as `ENABLE_SYSTEM_TASKS` or the `SHOW_*` flags. They come back behind the same off-by-default switches.

## Where the items live

About 1,440 live user-facing items and 100 dormant ones, plus the 78 backend items below.

| Checklist | Covers | Items |
|---|---|---|
| [research/features-prospecting-accounts.md](research/features-prospecting-accounts.md) | `PRO`, `PDT`, `ACC`, `ADT`, `CMP`, `IMP`, `DIA`, `MKT`, `SEQ`, `XC`: prospects, accounts and account sourcing, companies, import, dial, marketing inbound, sequences, cross-cutting rules | 655 live, 31 dormant |
| [research/features-pipeline-meetings-admin.md](research/features-pipeline-meetings-admin.md) | `SHL`, `ZIP`, `CAL`, `PIP`, `DEA`, `MTG`, `TSK`, `ANA`, `DRM`, `TEAM`, `SET`: app shell, Zippy, Aircall phone, pipeline, deals, meetings, tasks, analytics, data room, team, settings | 787 live, 70 dormant |
| This file, below | `JOB`, `WHK`, `INT`, `SYS`: scheduled jobs, webhooks, integrations, system behaviour | 21 + 5 + 16 + 36 |
| [research/api-and-jobs-inventory.md](research/api-and-jobs-inventory.md) | All 388 HTTP routes, 21 beat entries and 33 Celery tasks. Every route is reached through an item in one of the lists above | — |

## Prefix → new module → phase

| Prefix | Today | New module(s) | Phase |
|---|---|---|---|
| `SHL` | App shell: nav, mobile nav, global search, notifications, sign-in, session | App shell, platform auth, search, notifications | 1 (shell, auth), 2 (search), 3 (notifications) |
| `ACC`, `ADT`, `CMP` | Account sourcing, account detail, companies | `accounts` | 2 |
| `PRO`, `PDT` | Prospects list and board, prospect detail | `prospects` | 2 |
| `PIP`, `DEA` | Pipeline, deal drawer and detail | `deals` | 2 |
| `IMP` | Import page | `imports` | 2 (prospect and account CSV), 5 (unified wizard) |
| `TSK` | Tasks, task centre | `tasks` | 3 |
| `SEQ` | Sequences, outreach | `sequences` | 3 |
| `DIA`, `CAL` | Dial page, Aircall phone | `calls` | 3 |
| `MTG` | Meetings, pre-meeting assistance, meeting detail | `meetings`, `intelligence` | 4 |
| `ZIP` | Zippy, knowledge sources | `assistant`, `knowledge` | 4 |
| `MKT` | Marketing inbound, funnel | `marketing` | 4 |
| `ANA` | Sales analytics, performance | `analytics`, `reports` | 5 |
| `DRM` | Data room | `sales library` | 5 |
| `TEAM`, `SET` | Team management, settings | `admin`. Each settings section moves with its module | 5 |
| `JOB`, `WHK`, `INT`, `SYS` | Backend | As marked on each item below | As marked |

## Scheduled jobs (JOB): the 21 beat entries in `app/celery_app.py`

All times are UTC. "Self-gating" means the job runs every 15 minutes and decides for itself whether a report is due, using its configured schedule.

**Deals**
- [ ] JOB-01: Recalculate every deal's health score daily at 02:00. `tasks/health.recalculate_all_deal_health`. **deals, phase 2**
- [ ] JOB-05: Reconcile recent deal tasks four times an hour. `tasks/health.reconcile_recent_deal_tasks`. **tasks, phase 3**
- [ ] JOB-16: Remind the owner when a deal's next step is due, every 15 minutes. `tasks/deal_reminders`. **deals + notifications, phase 3**

**Email, prospects and sequences**
- [ ] JOB-06: Sync the shared Gmail inbox (the Zippy tracking mailbox) every 3 minutes. `tasks/email_sync.sync_gmail_inbox`. **email, phase 3**
- [ ] JOB-08: Sync each connected personal inbox, and that rep's calendar, every 10 minutes. `tasks/personal_email_sync`. **email, phase 3; meetings, phase 4**
- [ ] JOB-09: Advance multichannel cadences every 30 minutes. `tasks/cadence_scheduler`. **sequences, phase 3**
- [ ] JOB-14: Sync active Instantly campaigns every 15 minutes, as the fallback for missed webhooks. `tasks/instantly_sync`. **sequences, phase 3**
- [ ] JOB-17: Remind the SDR when a prospect's follow-up is due, every 15 minutes. `tasks/prospect_reminders`. **prospects + notifications, phase 3**

**Calls**
- [ ] JOB-20: Reap call recordings stuck in processing, every 30 minutes. `tasks/transcribe_call.reap_stuck_call_recordings`. **calls, phase 3**

**Meetings**
- [ ] JOB-07: Sync tl;dv meetings every 5 minutes. `tasks/tldv_sync`. **meetings, phase 4**
- [ ] JOB-15: Send due pre-meeting briefs every 30 minutes. `tasks/pre_meeting_brief`. **meetings, phase 4**
- [ ] JOB-19: Re-link unlinked meetings daily at 03:00. `tasks/meeting_relink`. **meetings, phase 4**
- [ ] JOB-21: Post the AE meeting reminder (tomorrow's account meetings) to Google Chat daily at 12:30. Non-prod is limited to allowlisted spaces. `tasks/ae_meeting_reminder`. **meetings, phase 4**

**Intelligence, marketing and Zippy**
- [ ] JOB-02: Purge expired Zippy-generated documents daily at 03:30. `tasks/zippy_documents`. **assistant, phase 4**
- [ ] JOB-03: Sync RecoTap daily at 04:00. `tasks/recotap.sync_recotap`. **intelligence, phase 4**
- [ ] JOB-04: Run a full RecoTap sync weekly, Sunday at 04:30. **intelligence, phase 4**
- [ ] JOB-18: Send the 24-hour "no activity yet" reminder for Marketing Inbound accounts, checked every 5 minutes. `tasks/marketing_assignment_reminders`. **marketing, phase 4**

**Reports**
- [ ] JOB-10: US pod call report (self-gating). `tasks/sales_reports.send_us_pod_call_report`. **reports, phase 5**
- [ ] JOB-11: India pod call report (self-gating). `tasks/sales_reports.send_india_pod_call_report`. **reports, phase 5**
- [ ] JOB-12: Weekly CRM digest, Mondays (self-gating). `tasks/weekly_digest`. **reports, phase 5**
- [ ] JOB-13: Weekly team activity report: calls, email and LinkedIn per AE and SDR, Mondays (self-gating). `tasks/team_activity_report`. **reports, phase 5**

On-demand background tasks (enrichment, ICP research, sourcing-upload processing, transcription, CRM import, Drive indexing, push sends) are covered by the `SYS` and `INT` items and by the UI items that start them.

## Webhooks (WHK): `app/api/v1/endpoints/webhooks.py`

The URLs stay the same. Each webhook gets provider-native verification, the inbox and replay (PLAN §4.4).

- [ ] WHK-01: **Instantly.** Campaign events update prospects, sequences and activities: sent, opened, clicked, replied, bounced, unsubscribed, interested / not interested, meeting booked / completed. Replies get sentiment and intent classification. The campaign sync (JOB-14) also reconciles open and click counts and makes sure open tracking is on for active campaigns. `:710`. **sequences, phase 3**
- [ ] WHK-02: **Fireflies.** Meeting transcripts and summaries. `:1264`. **meetings, phase 4**
- [ ] WHK-03: **tl;dv.** Meetings and transcripts. `:1297`. **meetings, phase 4**
- [ ] WHK-04: **Aircall.** Call events become call activities, with call status and notes on the prospect. `:1321`. **calls, phase 3**
- [ ] WHK-05: **RB2B.** Website-visitor signals. `:1671`. **intelligence, phase 4**

## Integrations (INT): behaviour beyond the screens

**Google**
- [ ] INT-01: **Google sign-in.**
  - Restricted to Beacon's domains.
  - beaconli.com and beaconli.co identities auto-link to the matching beacon.li user and inherit its role (owner decision; keep as is).
  - `endpoints/auth.py`, `models/user_alias.py`. **platform, phase 1**
- [ ] INT-02: **Zippy tracking mailbox.**
  - Reps CC it on outbound mail so the CRM sees the send.
  - Every account and deal has a "Zippy ID" CC alias (`email_cc_alias`).
  - `services/zippy_tagging.py`. **email, phase 3**
- [ ] INT-03: **Personal Gmail sync.**
  - A rep can have several connected mailboxes: their beacon.li login plus the alternate sending domains (`services/email_connections.py`).
  - Mail is matched to deals and contacts.
  - Send from a personal mailbox (`/personal-email-sync/send`).
  - **email, phase 3**
- [ ] INT-04: **Google Calendar sync into meetings.** Events are matched in three passes, and meetings where every attendee is internal are dropped (`services/calendar_sync.py`, `services/internal_domains.py`). **meetings, phase 4**
- [ ] INT-05: **Report-sender Gmail account** that delivers every scheduled report (`services/report_delivery.py`). **reports, phase 5**
- [ ] INT-06: **Resend email** for meeting automation and intelligence emails (`clients/resend_client.py`). **meetings, phase 4**
- [ ] INT-07: **Drive knowledge indexing** for personal and admin folders, feeding semantic search for Zippy (`services/knowledge_indexer.py`, `knowledge_search.py`). **knowledge, phase 4**
- [ ] INT-08: **Google Chat posts** (`tasks/ae_meeting_reminder.py`). **meetings, phase 4**

**Sales tools**
- [ ] INT-09: **Instantly API.**
  - Campaigns and leads.
  - Per-lead removal and blocklist for do-not-contact, not-interested and meeting-booked prospects.
  - Webhook registration with a secret header.
  - `clients/instantly.py`. **sequences, phase 3**
- [ ] INT-10: **Aircall API and the Aircall Everywhere softphone** (`clients/aircall.py`, `components/AircallPhone.tsx`). **calls, phase 3**
- [ ] INT-13: **RecoTap.**
  - Pull account signals: journey stage, score, intent.
  - Push accounts, deals and sales activities.
  - `services/recotap*.py`. **intelligence, phase 4**
- [ ] INT-14: **Enrichment waterfall.**
  - Apollo → Hunter → BuiltWith, plus web search, Playwright scraping and news.
  - Free and paid tiers (`services/enrichment_orchestrator.py`, `services/account_sourcing.py`).
  - **accounts, phase 2; intelligence, phase 4**
- [ ] INT-15: **ClickUp import**, non-destructive since October (`services/clickup_import.py`). **imports, phase 5**

**AI and notifications**
- [ ] INT-11: **OpenAI.** Whisper transcription for in-app call recordings, and embeddings (`tasks/transcribe_call.py`, `clients/openai_embeddings.py`). **calls, phase 3; knowledge, phase 4**
- [ ] INT-12: **Anthropic Claude.** Zippy, AI tasks, briefs, reply sentiment, call disposition, MEDDPICC assist, outreach generation, demo generation, email classification. Model IDs move to config. **Per module**
- [ ] INT-16: **Web push (VAPID).** Subscriptions are per device, and sends are queued (`services/push.py`, `tasks/push.py`). **notifications, phase 3**

## System behaviour (SYS): rules with no screen of their own

### Platform

**Access and identity**
- [ ] SYS-01: **Roles and capabilities.**
  - Roles: admin, superadmin, AE, SDR, marketing, agency.
  - Capability toggles: `crm_import`, `prospect_migration`, `manage_team`, `run_pre_meeting_intel`, `manage_reports` (`services/permissions.py`).
  - **platform, phase 1**
- [ ] SYS-02: **Open in-team access, kept by owner decision.** Anyone can:
  - view, edit or delete any meeting;
  - hard-delete prospects;
  - complete teammates' sequence tasks.

  The other ownership-based edit rules stay as they are today (`services/record_access.py`, `contact_access.py`). **platform, phase 1**
- [ ] SYS-03: **Impersonation ("view as").** **platform, phase 1**
- [ ] SYS-04: **Sign-in and sessions.** One-time-code sign-in exchange; a session-expiry prompt that keeps typed work. **platform, phase 1**

**Safety and operations**
- [ ] SYS-05: **Realtime board updates** over SSE with Redis pub/sub (`services/realtime.py`). **platform, phase 1; deals, phase 2**
- [ ] SYS-29: **Input and output guards.**
  - CSV formula-injection guard on exports.
  - Upload size limits.
  - URL safety for links (http/https only) and for server-side fetches (no private addresses).
  - `services/csv_safety.py`, `upload_limits.py`, `core/url_safety.py`.
  - **platform, phase 1**
- [ ] SYS-33: **Prometheus `/metrics`;** Sentry where configured. **platform, phase 1**

### Accounts, prospects and deals

**Accounts**
- [ ] SYS-08: **Account status.** Status changes automatically on signals, and every change is recorded through a single write path (`services/account_status*.py`). **accounts, phase 2**
- [ ] SYS-12: **ICP scoring and enrichment.**
  - ICP scoring, 0–100 with tiers (`services/icp_scorer.py`).
  - The ICP research pipeline (`icp_intelligence.py`).
  - Tiered enrichment (`account_sourcing.py`).
  - A verified domain resolver (`domain_resolver.py`).
  - **accounts, phase 2; intelligence, phase 4**
- [ ] SYS-23: **Assignment emails** when an account gets or changes its AE/SDR (`services/account_assignment_notify.py`). **accounts, phase 2**
- [ ] SYS-24: **Reassignment.** The SDR reassignment cascade, and bulk account reassignment from a CSV/XLSX upload (`services/sdr_reassignment.py`, `assignment_upload.py`). **accounts, phase 2**
- [ ] SYS-28: **Deletes and resets.**
  - Account soft delete, restore and merge (`services/company_lifecycle.py`).
  - FK-safe hard deletes (`record_purge.py`).
  - The admin Danger Zone resets (`data_reset.py`).
  - **accounts, phase 2; admin, phase 5**

**Prospects**
- [ ] SYS-07: **Disposition effects.** Call dispositions and LinkedIn touches flow back into prospect status, sequences, Instantly membership and deal suggestions (`services/disposition_effects.py`). **prospects + sequences, phase 3**
- [ ] SYS-13: **Prospect enrichment.** Persona classification from title and seniority, plus offline time-zone inference per prospect (`services/persona_classifier.py`, `timezone_infer.py`). **prospects, phase 2**

**Deals**
- [ ] SYS-09: **History tables.** Deal stage history and prospect disposition history, each written through a single write path (`services/deal_stage_history.py`, `contact_disposition_history.py`). **deals and prospects, phase 2**
- [ ] SYS-10: **Deal health and flags.**
  - A 0–100 health score (`services/deal_health.py`).
  - Green, yellow and red flags plus a forecast bucket, derived from MEDDPICC (`deal_flags.py`).
  - **deals, phase 2**
- [ ] SYS-11: **Linking.**
  - The deal ↔ account ↔ prospect stakeholder linker (`services/deal_linker.py`).
  - Orphaned deals and contacts are auto-mapped to a new account (`company_auto_mapping.py`).
  - **deals and accounts, phase 2**
- [ ] SYS-26: **Close reasons.** A structured close-reason enum, with a backfill of historical free text (`services/close_reason_backfill.py`). **deals, phase 2**
- [ ] SYS-35: **Unified timeline** of activities and meetings per contact and deal (`services/timeline.py`), plus one definition of "activity that counts for a deal" (`deal_activity.py`). **timeline, phase 2**
- [ ] SYS-36: **JSON Merge Patch** for `qualification` and `enrichment_data` writes (`services/json_merge_patch.py`). This becomes per-dimension rows in the new design (PLAN §4.3). **deals, phase 2**

### Engagement

**Sequences**
- [ ] SYS-14: **Reply classification.** Sentiment and intent for inbound Instantly replies (`services/reply_sentiment.py`). **sequences, phase 3**
- [ ] SYS-17: **Outreach generator.** Persona-aware email sequences and LinkedIn messages (`services/outreach_generator.py`). **sequences, phase 3**
- [ ] SYS-21: **Sequence lifecycle reconciler** ("is this prospect's sequence actually working?") (`services/sequence_lifecycle.py`). **sequences, phase 3**

**Notifications and tasks**
- [ ] SYS-06: **In-app notifications.** Detectors raise them centrally (`services/notifications.py`), with the "Accept creates deal" pattern. **notifications, phase 3**
- [ ] SYS-20: **System-generated tasks**, dormant because `ENABLE_SYSTEM_TASKS = False` in prod.
  - The AI emitter: T-STAGE, T-AMOUNT, T-CLOSE, T-MEDPICC, T-CONTACT.
  - The deterministic T-CRITICAL rules.
  - Stage playbooks and prospect hygiene.
  - `services/ai_task_emitter.py`, `critical_task_rules.py`, `deal_stage_playbook.py`, `prospect_hygiene.py`, `system_task_store.py`.
  - **tasks, phase 4, behind the same switch**
- [ ] SYS-34: **Execution tracker.** Assignment updates per account or prospect, with a summary (`endpoints/execution_tracker.py`). **Dropped by the owner on 2026-10-27; not rebuilt.**

**Calls and meetings**
- [ ] SYS-15: **Call classification.** AI call disposition from transcripts (`services/call_disposition_ai.py`), and L1/L2/L3 call levels (`call_levels.py`). **calls, phase 3; meetings, phase 4**
- [ ] SYS-16: **Briefs.**
  - The pre-call brief (`services/precall_brief.py`).
  - Multi-source pre-meeting intelligence (`pre_meeting_intelligence.py`).
  - The company account brief (`pre_meeting.py`).
  - The contact stakeholder profile (`contact_intelligence.py`).
  - **calls, phase 3; meetings, phase 4**
- [ ] SYS-30: **Internal-only meetings dropped.** A single list of internal email domains drives it (`services/internal_domains.py`). **meetings, phase 4**

### Intelligence, marketing, reports and Zippy

**Marketing**
- [ ] SYS-22: **Marketing inbound.**
  - Channel and origin helpers (`services/marketing_origin.py`).
  - Assignment tracking (`marketing_assignment_tracking.py`).
  - The alert email to marketing when leads are added (`marketing_notify.py`).
  - **marketing, phase 4**
- [ ] SYS-25: **Events.** Event-tag normalisation on prospects and accounts, and the shared editable event-options list (`services/event_tags.py`, `event_options.py`). **marketing, phase 4**

**Reports and analytics**
- [ ] SYS-27: **One metric dictionary** shared by dashboards and reports (`services/performance_metrics.py`, `metric_definitions.py`). **analytics, phase 5**
- [ ] SYS-31: **Analytics settings.** Business-day maths for stuck and stalled deals; analytics settings with lazy defaults (`services/business_days.py`, `analytics_settings.py`). **analytics, phase 5**
- [ ] SYS-32: **Job health and System Health page** (`models/job_health.py`, `endpoints/admin_health.py`). **admin, phase 5**

**Zippy and sales content**
- [ ] SYS-18: **Custom demo generator.** PDF/DOCX or editor content becomes a branded demo (`services/demo_generator.py`). **sales library, phase 5**
- [ ] SYS-19: **Zippy agent.**
  - The tool catalogue.
  - Confirm-before-write actions.
  - Generated documents (docx, xlsx, pptx).
  - RAG over Drive and sales resources.
  - `services/zippy_*.py`, `knowledge_context.py`.
  - **assistant, phase 4**

## Known overlaps and open calls from the inventories

- **Overlaps.** A few shared components are listed in both UI checklists: the company picker, multi-select filter, board/table toggle, card pager, event chips and the event list. When ticking, count them once.
- **Bugs recorded as current behaviour.** Some items describe behaviour that is probably a bug (each checklist ends with a cross-cutting section listing them). The rewrite keeps the feature and fixes the behaviour, noting the change on the item.
- **Two date fields on deals.** `close_date_est` is labelled "Date of meeting" but filters and analytics treat it as the close date. The rewrite needs an owner decision on which field means what (PLAN §10).
