from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "beacon_crm",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=[
        "app.tasks.enrichment",
        "app.tasks.health",
        "app.tasks.tldv_sync",
        "app.tasks.personal_email_sync",
        "app.tasks.deal_documents",
        "app.tasks.outreach_aliases",
        "app.tasks.google_sync",
        "app.tasks.tool_sync",
        "app.tasks.lead_scoring",
        "app.tasks.platform_sends",
        "app.tasks.alert_rules",
        "app.tasks.meeting_outcomes",
        "app.tasks.account_upkeep",
        "app.tasks.knowledge_sources",
        "app.tasks.sequence_runner",
        "app.tasks.outreach_sending",
        "app.tasks.migration",
        "app.tasks.sales_reports",
        "app.tasks.weekly_digest",
        "app.tasks.team_activity_report",
        "app.tasks.instantly_sync",
        "app.tasks.pre_meeting_brief",
        "app.tasks.transcribe_call",
        "app.tasks.deal_reminders",
        "app.tasks.prospect_reminders",
        "app.tasks.marketing_assignment_reminders",
        "app.tasks.marketing_audits",
        "app.tasks.meeting_relink",
        "app.tasks.ae_meeting_reminder",
        "app.tasks.notifications",
        "app.tasks.event_approval_replies",
        "app.tasks.content_sequences",
        "app.tasks.tool_publish",
        "app.tasks.content_publish_status",
        "app.tasks.marketing_backlog",
        "app.tasks.backlog_todo",
        "app.tasks.review_asks",
        "app.tasks.expansion_sync",
        "app.tasks.permission_tasks",
        "app.tasks.event_task_sweep",
        "app.tasks.event_readiness",
        "app.tasks.event_post_review",
        "app.tasks.sourcing",
        "app.tasks.deal_cycle",
        "app.tasks.linkedin_posts",
        "app.tasks.feedback",
        "app.tasks.meddpicc",
        # Sweeps expired rows out of zippy_generated_docs. Pulls in
        # zippy_docs.storage only (model + session), never the document
        # generators — the worker still has no reason to import python-docx.
        "app.tasks.zippy_documents",
        # Beacon <-> Recotap. The integration had no schedule at all before this:
        # the pull ran only on a UI button press and the account push last ran
        # 2026-06-26, so the Account Sourcing funnel presented stale data as live
        # ABM intent.
        "app.tasks.recotap",
        # Browser push sends, queued so a notification never waits on up to 5 s
        # per device inside the request that created it.
        "app.tasks.push",
        # Drive knowledge indexing: long-running, so it runs here instead of
        # inside the admin's API request.
        "app.tasks.knowledge_indexing",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    # Safety net: without a global time limit, one hung HTTP call (Gmail,
    # Instantly, tl;dv ...) wedges a worker slot forever. Generous enough for
    # the longest legit batch jobs; tasks may still override per-task (e.g.
    # sync_personal_inbox sets 1800).
    #
    # These only take effect on the prefork pool — enforcing them means killing
    # the child process running the task, which a single-process pool cannot do.
    # The default worker ran `--pool=solo` until 2026-08-15, so this safety net
    # was silently inert on exactly the queue that makes the long HTTP calls.
    # See deploy/gtm-chart/templates/backend/worker.yaml.
    task_time_limit=3600,
    task_soft_time_limit=3300,
    # Acknowledge a task only after it finishes, so a worker that dies mid-task
    # (OOM kill, node drain, rollout) puts the message back instead of dropping
    # it. Celery's default acks-early means every deploy silently discards
    # whatever was in flight.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Pairs with acks_late: reserve one task at a time. The default of 4 lets a
    # single worker sit on three more messages it cannot start, which both
    # delays them and widens the window in which a crash loses them.
    worker_prefetch_multiplier=1,
    # Redis redelivers an unacknowledged message after visibility_timeout. It
    # defaults to 3600s — exactly task_time_limit — so a task running near its
    # limit could be handed to a second worker and run twice. Keep it clear of
    # the limit so redelivery only ever means "the worker really is gone".
    broker_transport_options={"visibility_timeout": 7200},
    # Result blobs are only read by short-lived status pollers (imports,
    # enrichment) — don't let beat-task results pile up in Redis for the
    # default 24h.
    result_expires=3600,
    # Route user-triggered tasks to priority queue so they're never blocked by long-running syncs
    task_routes={
        "app.tasks.enrichment.process_sourcing_upload_task": {"queue": "priority"},
        "app.tasks.enrichment.icp_research_single_task": {"queue": "priority"},
        "app.tasks.enrichment.icp_research_free_task": {"queue": "priority"},
        "app.tasks.enrichment.icp_research_batch_task": {"queue": "priority"},
        # Real-time call transcription — rep is waiting on this in the UI.
        "app.tasks.transcribe_call.transcribe_call_task": {"queue": "priority"},
    },
    # Daily deal health recalculation at 02:00 UTC
    beat_schedule={
        "recalculate-deal-health-daily": {
            "task": "app.tasks.health.recalculate_all_deal_health",
            "schedule": crontab(hour=2, minute=0),
        },
        # Drop Zippy-generated documents past their retention window. Off-peak
        # and daily: the table gains a handful of rows a month at most, so this
        # is housekeeping, not a hot path.
        # Deal email attachments past 180 days open from Gmail (spec 53.2). Counts only until DEAL_DOCUMENTS_OFFLOAD is on.
        "offload-old-deal-email-attachments": {
            "task": "app.tasks.deal_documents.offload_old_email_attachments",
            "schedule": crontab(hour=3, minute=45),
        },
        # Search Console and GA4 for last week into the metric store (gtm.modules.google_sync). Tuesday 11:00 IST = 05:30 UTC. Does nothing while the switch is off.
        # The other marketing tools' numbers (gtm.modules.tool_sync): 06:00 IST = 00:30 UTC. A tool that is off is skipped.
        "tool-sync-daily": {
            "task": "app.tasks.tool_sync.daily_sync",
            "schedule": crontab(hour=0, minute=30),
        },
        # Lead scores again, because activity points fade with age (gtm.modules.lead_scoring): 00:00 IST = 18:30 UTC. Sets bands only; sends nothing.
        "lead-scoring-nightly": {
            "task": "app.tasks.lead_scoring.nightly_score",
            "schedule": crontab(hour=18, minute=30),
        },
        # The conversion events to review, built each morning at 09:00 IST = 03:30 UTC (gtm.modules.platform_sends). Builds rows only; a person clicks Send.
        "platform-events-morning": {
            "task": "app.tasks.platform_sends.morning_build",
            "schedule": crontab(hour=3, minute=30),
        },
        # Who has what waiting in Demand gen (gtm.modules.demand_nudges), 09:15 IST = 03:45 UTC, after the batch above. Rings the bell once a day per thing; sends nothing outside the CRM.
        "demand-gen-nudges-morning": {
            "task": "app.tasks.platform_sends.morning_nudges",
            "schedule": crontab(hour=3, minute=45),
        },
        "google-sync-weekly": {
            "task": "app.tasks.google_sync.weekly_sync",
            "schedule": crontab(hour=5, minute=30, day_of_week=2),
        },
        # Reps' Gmail aliases on outreach domains, listed as found until the rep turns one on (gtm.modules.outreach.alias_find).
        "find-outreach-aliases-daily": {
            "task": "app.tasks.outreach_aliases.find_aliases",
            "schedule": crontab(hour=3, minute=15),
        },
        "purge-expired-zippy-documents": {
            "task": "app.tasks.zippy_documents.purge_expired_zippy_documents",
            "schedule": crontab(hour=3, minute=30),
        },
        # Pull Recotap signals, derive CRM journey stages, push accounts + deals.
        # 04:00 UTC (09:30 IST) so the funnel is current before the India pod
        # starts, and clear of the 02:00/03:30 jobs above. The task self-skips
        # when no API key is configured, so it is inert in dev and sandbox.
        "sync-recotap-daily": {
            "task": "app.tasks.recotap.sync_recotap",
            "schedule": crontab(hour=4, minute=0),
        },
        # Weekly full re-pull. Recotap's incremental lastSync window never
        # reports deletions, so without a periodic complete pass an account
        # removed on their side would linger in our copy forever.
        "sync-recotap-full-weekly": {
            "task": "app.tasks.recotap.sync_recotap",
            "schedule": crontab(hour=4, minute=30, day_of_week=0),
            "kwargs": {"full": True},
        },
        "reconcile-recent-deal-tasks": {
            "task": "app.tasks.health.reconcile_recent_deal_tasks",
            # Every 15 min — paired with batch_size=40 in app.tasks.health to
            # keep AI-task lag under ~30 min p95. Hourly was producing >24h
            # lag because throughput (288 deals/day) was below the active
            # deal count.
            "schedule": crontab(minute="2,17,32,47"),
        },
        "sync-tldv-meetings": {
            "task": "app.tasks.tldv_sync.sync_tldv_meetings",
            "schedule": 300,  # every 5 min — matches tldv_sync_interval_minutes default; task self-throttles internally
        },
        # Team knowledge: fetch pending Google sources and re-fetch changed ones (an unchanged file isn't downloaded).
        "resync-knowledge-sources": {
            "task": "app.tasks.knowledge_sources.resync_knowledge_sources",
            "schedule": 1800,  # every 30 minutes
        },
        # The Data room's sheets and the files they list, read into team knowledge for Zippy (unchanged files aren't downloaded).
        "read-data-room": {
            "task": "app.tasks.knowledge_sources.read_data_room",
            "schedule": 21600,  # every 6 hours
        },
        # The alert rules the Head of Sales switches on (Settings → Alerts). Hourly:
        # each alert says itself once, so a run that finds nothing new sends nothing.
        "run-alert-rules-hourly": {
            "task": "app.tasks.alert_rules.run_alert_rules",
            "schedule": crontab(minute=7),
        },
        # Meetings marked held from a recording, a stage move or a follow-up email
        # (gtm.modules.meetings.autoheld). Never touches an outcome a rep set.
        "mark-meetings-held-hourly": {
            "task": "app.tasks.meeting_outcomes.mark_meetings_held",
            "schedule": crontab(minute=17),
        },
        # When something happens on an account a person has decided about, ask them
        # (gtm.modules.accounts.upkeep). Never changes their decision.
        "account-upkeep-hourly": {
            "task": "app.tasks.account_upkeep.run_account_upkeep",
            "schedule": crontab(minute=27),
        },
        "sync-all-personal-inboxes": {
            "task": "app.tasks.personal_email_sync.sync_all_personal_inboxes",
            "schedule": 600,  # every 10 minutes — enqueues one task per connected user
        },
        # Walk each contact's multichannel sequence plan and create tasks for
        # non-email steps when their day_offset has arrived. Runs once every
        # 30 min — tight enough for a call step to appear the same day, loose
        # enough to avoid thrashing the task table.
        # Sequences: send what's due from each rep's own Gmail (gtm.modules.sequences decides; this job sends).
        "run-sequences": {
            "task": "app.tasks.sequence_runner.run_sequences",
            "schedule": 60,
        },
        "send-us-pod-call-report-daily": {
            "task": "app.tasks.sales_reports.send_us_pod_call_report",
            "schedule": crontab(minute="*/15"),
        },
        # India pod report — same 15-min cadence; the task self-gates on its own
        # config block (india_sales_report): enabled flag, send_days, send time,
        # and dedup key. Default-off until verified, then flip enabled=true.
        "send-india-pod-call-report-daily": {
            "task": "app.tasks.sales_reports.send_india_pod_call_report",
            "schedule": crontab(minute="*/15"),
        },
        # Weekly CRM activity digest — self-gates on its own config block
        # (weekly_digest): enabled flag, Monday-only send_days, send time, and
        # a per-week dedup key. Default 9:00 AM Asia/Kolkata.
        "send-weekly-crm-digest": {
            "task": "app.tasks.weekly_digest.send_weekly_digest",
            "schedule": crontab(minute="*/15"),
        },
        # Weekly Calls/Email/LinkedIn team activity report — self-gates on its
        # own config block (team_activity_report): enabled flag, Monday-only
        # send_days, send time, and a per-week dedup key. Default 9:30 AM
        # Asia/Kolkata (staggered 30 min after the CRM digest above).
        "send-team-activity-report": {
            "task": "app.tasks.team_activity_report.send_team_activity_report",
            "schedule": crontab(minute="*/15"),
        },
        # Instantly is no longer used (Rakesh, 16 Nov 2026), so its campaign sync is not scheduled: every run was failing. The task
        # (app.tasks.instantly_sync) and everything it wrote stay as they are; System health lists scheduled jobs only, so its row
        # goes from the screen while its job_health history stays in the table.
        # Nudge reps when a deal's next step comes due. Runs every 15 min; the
        # notification dedup_key keeps each due date to a single reminder.
        "send-due-next-step-reminders": {
            "task": "app.tasks.deal_reminders.send_due_next_step_reminders",
            "schedule": 900,
        },
        # SDR equivalent: nudge the owning rep when a prospect follow-up is due.
        "send-due-prospect-followup-reminders": {
            "task": "app.tasks.prospect_reminders.send_due_prospect_followup_reminders",
            "schedule": 900,
        },
        # Marketing Inbound: one reminder when an assigned account is still
        # untouched 24h later. Every 5 minutes so it lands close to the mark.
        # Marketing audits that are due (daily/weekly/monthly). Hourly; does nothing while the audit switch is OFF.
        "start-due-marketing-audits": {
            "task": "app.tasks.marketing_audits.start_due_marketing_audits",
            "schedule": 3600,
        },
        "send-due-marketing-assignment-reminders": {
            "task": "app.tasks.marketing_assignment_reminders.send_due_marketing_assignment_reminders",
            "schedule": 300,
        },
        # Backfill: re-link meetings whose company/deal/contact did not exist
        # when they synced (live sync links only once, at ingest). Daily at
        # 03:00 UTC — off-peak, and the matcher only touches still-unlinked
        # meetings, so a re-run is cheap and idempotent.
        "relink-unlinked-meetings-daily": {
            "task": "app.tasks.meeting_relink.relink_unlinked_meetings_task",
            "schedule": crontab(hour=3, minute=0),
        },
        # Fail call recordings abandoned mid-pipeline by a worker that died.
        # Every 30 min: the reaper's own cutoff (2h) decides what is stuck, so
        # the schedule only sets how quickly a rep stops staring at a spinner.
        "reap-stuck-call-recordings": {
            "task": "app.tasks.transcribe_call.reap_stuck_call_recordings",
            "schedule": 1800,
        },
        # Agent Studio research: fire what's scheduled, start what's queued and poll what's
        # running. Each minute, so a button press starts quickly and a run is read at the
        # spec's interval; a tick with nothing to do costs two small queries.
        # Campaign email through outreach inboxes: what's due each minute, and what came back every 3 (spec 22).
        "send-outreach-email": {
            "task": "app.tasks.outreach_sending.send_outreach_email",
            "schedule": 60,
        },
        "sync-outreach-inboxes": {
            "task": "app.tasks.outreach_sending.sync_outreach_inboxes",
            "schedule": 180,
        },
        # "migration-tick" (app.tasks.migration.run_migration, every 20 s) is no longer scheduled: the migration is finished (Rakesh, 16 Nov
        # 2026). The task, the migration module, its Settings screen and its tables stay. Nothing on that screen that waits for a tick runs now.
        "sourcing-tick": {
            "task": "app.tasks.sourcing.sourcing_tick",
            "schedule": 60,
        },
        # Spec 47: new LinkedIn posts looked up in the CRM and sent to the Intent Tracking Agent, once its slot is on.
        "linkedin-posts-tick": {
            "task": "app.tasks.linkedin_posts.linkedin_posts_tick",
            "schedule": 60,
        },
        # Spec 33: meetings, notes, documents, reminders and what reps have approved.
        "deal-cycle-tick": {
            "task": "app.tasks.deal_cycle.deal_cycle_tick",
            "schedule": 60,
        },
        # Each morning from 06:00 PT: MEDDPICC pending, one list per AE, after reading the notes that changed.
        "meddpicc-morning": {
            "task": "app.tasks.meddpicc.meddpicc_morning",
            "schedule": 900,
        },
        # The AI read of new feedback. Does nothing until an approver turns it on in Settings → Feedback.
        "feedback-tick": {
            "task": "app.tasks.feedback.feedback_tick",
            "schedule": 60,
        },
        # Settings → Notifications: what's due, then what's queued. The demos digest runs from
        # here too, at the time its rule says (6 PM IST unless someone changes it).
        "notifications-tick": {
            "task": "app.tasks.notifications.notifications_tick",
            "schedule": 60,
        },
        # Event approval requests: emailed replies become notes. OFF: the task ends at once unless both approval_email_enabled and
        # approval_email_reply_capture_enabled are on (event settings).
        "capture-approval-replies": {
            "task": "app.tasks.event_approval_replies.capture_approval_replies",
            "schedule": 300,
        },
        # Marketing content sequences: one run per approved sequence per period (off until an admin turns the switch on). Daily, 05:00 UTC.
        "run-content-sequences": {
            "task": "app.tasks.content_sequences.run_content_sequences",
            "schedule": crontab(hour=5, minute=0),
        },
        # Marketing publish slots (LinkedIn, Brevo, Gmail drafts): was a staged piece sent, is a post still up. Read-only; does nothing while every slot is off. Hourly at :23.
        "check-tool-publish-status": {
            "task": "app.tasks.tool_publish.check_tool_publish_status",
            "schedule": crontab(minute=23),
        },
        # Marketing website status check: hourly at :17, every page or article on the website staging area is asked about (live, edited, removed). Does nothing while the Studio slot marketing.content_publish is OFF.
        "check-content-publish-status": {
            "task": "app.tasks.content_publish_status.check_content_publish_status",
            "schedule": crontab(minute=17),
        },
        # Marketing backlog (X-8): one Studio run per plan channel for new ideas, weekly (Monday 04:20 UTC). OFF: it does nothing while the slot marketing.intel_suggest is off (its default).
        "ask-backlog-ideas": {
            "task": "app.tasks.marketing_backlog.ask_for_ideas",
            "schedule": crontab(hour=4, minute=20, day_of_week=1),
        },
        # Marketing backlog from technical SEO (a CRM rule, no agent, no spend): refresh / fix / AI-answer-gap ideas as Suggested items, weekly (Monday 04:40 UTC).
        "suggest-seo-ideas": {
            "task": "app.tasks.marketing_backlog.suggest_seo_ideas",
            "schedule": crontab(hour=4, minute=40, day_of_week=1),
        },
        # Marketing backlog to-do (My day): daily 03:50 UTC (09:20 IST), one grouped item per channel and kind, and the guarded auto-ask. Each part does nothing while its own switch is OFF (both default OFF).
        "sweep-backlog-todo": {
            "task": "app.tasks.backlog_todo.sweep_backlog_todo",
            "schedule": crontab(hour=3, minute=50),
        },
        # Marketing review asks: on the 1st at 06:00 UTC, drafts one Review ask per eligible customer for its account owner (off until an admin turns the monthly check on). It never sends.
        "draft-review-asks": {
            "task": "app.tasks.review_asks.draft_review_asks",
            "schedule": crontab(hour=6, minute=0, day_of_month=1),
        },
        # Marketing expansion records: a go-live milestone and play card for each new Closed Won customer (off until an admin turns the switch on). Daily, 05:30 UTC.
        "sync-expansion": {
            "task": "app.tasks.expansion_sync.sync_expansion",
            "schedule": crontab(hour=5, minute=30),
        },
        # Marketing expansion check (D42-1, slot marketing.advocacy.expansion): a play card for each anniversary or coming renewal that has just arrived (off until an admin turns the switch on). Daily, 06:00 UTC.
        "check-expansion": {
            "task": "app.tasks.expansion_sync.check_expansion",
            "schedule": crontab(hour=6, minute=0),
        },
        # Marketing permission tasks (D37-3): 'Record permission' for each new customer's owner, a quarterly review for the keeper (off until an admin turns the switch on). Daily, 06:20 UTC.
        "raise-permission-tasks": {
            "task": "app.tasks.permission_tasks.raise_permission_tasks",
            "schedule": crontab(hour=6, minute=20),
        },
        # Event tasks: hourly at :07, one open task per owned and dated item. Skipped (the first query ends it) while the Event tasks switch is OFF.
        "sweep-event-tasks": {
            "task": "app.tasks.event_task_sweep.sweep_event_tasks",
            "schedule": crontab(minute=7),  # a fixed minute each hour: an interval counts from beat start, so every deploy would restart the clock
        },
        # Event readiness: once a day (08:07 IST), one report per booked event in its last three weeks.
        "check-event-readiness": {
            "task": "app.tasks.event_readiness.check_event_readiness",
            "schedule": crontab(hour=2, minute=37),
        },
        # Post-event review: once a day (08:20 IST), ask for the reviews whose day has come (five days after Done).
        "ask-post-event-reviews": {
            "task": "app.tasks.event_post_review.ask_post_event_reviews",
            "schedule": crontab(hour=2, minute=50),
        },
    },
)

# Connect the job-health signal handlers (import side-effect registers them).
# Records every beat-scheduled task's last run/status into job_health for the
# admin System Health panel. Imported here so any worker/beat process that
# loads the Celery app also wires up tracking.
from app.tasks import job_health_signals  # noqa: E402,F401
import app.services.contact_audit  # noqa: E402,F401  (prospect activity-log listeners)

# A worker process only imports the models its tasks name, but many tasks write rows whose foreign keys point at other tables (mp_metric_value -> mp_motion, asset_metrics -> marketing_assets...).
# Without every table known the first such write fails with NoReferencedTableError (the first live Brevo run, 17 Nov), and the test process hides it because it imports the whole app. So the worker
# loads every MODEL module of the new stack once, here (app/worker_models.py): not gtm.app, which would drag the document libraries into the worker (the zippy storage guard forbids that).
try:
    from app.worker_models import load_all_models  # noqa: E402

    load_all_models()
except Exception:  # noqa: BLE001
    import logging

    logging.getLogger(__name__).exception("celery_app: could not load every model; tasks that write across modules may fail")

