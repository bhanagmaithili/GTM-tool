"""Settings → Notifications: chat spaces, rules, the settings around them, and a log of every send.

The starting rules are spec 10.4. People the spec names are looked up here by their first name, as nothing else ties a
name to an address, and all of it stays editable. The demos digest's beat schedule moves onto its rule, at the same time.

Revision ID: 190
Revises: 189
Create Date: 2026-10-30
"""
import json
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "190"
down_revision = "189"
branch_labels = None
depends_on = None

RAKESH = "rakesh@beacon.li"
DEEPAK = "dk@beacon.li"

HIGH_INTENT_CHAT = """🔥 HIGH INTENT: {company} — {trigger}
Deal: {stage} · Owner: {owner} · {days_in_stage} days in stage · Intent {score}/10 ({trend}){owner_note}
Why now: {why_now}
Past context: {past_context}
Who to contact: {contacts}
Next step: {next_step}
Evidence: {evidence}
Open in CRM: {url}"""
HIGH_INTENT_EMAIL = """{company} — {trigger}
Deal: {stage} · Owner: {owner} · {days_in_stage} days in stage · Intent {score}/10 ({trend}){owner_note}
Why now: {why_now}
Past context: {past_context}
Who to contact: {contacts}
Next step: {next_step}
Evidence: {evidence}"""
ACTIVE_CHAT = """⚠️ {kind}: {company} — {trigger}
Deal: {stage} · Owner: {owner} · {days_in_stage} days in stage · Intent {score}/10 ({trend})
Why now: {why_now}
Who to contact: {contacts}
Next step: {next_step}
Evidence: {evidence}
Open in CRM: {url}"""
CHAMPION_EMAIL = """{person} has moved on from {company}, and now works at {new_company} as {person_title}.
Deal: {stage} · Owner: {owner}{owner_note}
Why now: {why_now}
Next step: {next_step}
Evidence: {evidence}
{new_company} is on the Account Backlog's action items, with this alert."""
PRE_EVENT_TEXT = """📍 {event} is in {days} days ({date}, {location})
Watched companies taking part: {count}
{companies}"""


def _rules(annie: str | None, john: str | None) -> list[dict]:
    people = [email for email in (RAKESH, annie, john) if email]
    return [
        {"key": "champion_moved", "name": "Champion moved", "event": "intent.high_trigger", "position": 10, "exclusive": True, "filters": {"kinds": ["champion_moved"]}, "send_email": True, "recipients": {"owner": True, "emails": [RAKESH, *([annie] if annie else [])]},
         "email_subject": "Champion moved: {person} — {company}", "email_template": CHAMPION_EMAIL},
        {"key": "active_deal_alert", "name": "Active deal alert", "event": "intent.high_trigger", "position": 20, "exclusive": True, "filters": {"segments": ["active"], "kinds": ["deal_risk", "deal_acceleration"], "owner": "has"}, "space": "high_intent", "send_email": True, "recipients": {"ae": True}, "tags": {"ae": True}, "dedupe_hours": 168,
         "chat_template": ACTIVE_CHAT, "email_subject": "{kind}: {company} — {trigger}", "email_template": HIGH_INTENT_EMAIL},
        {"key": "high_intent_no_owner", "name": "High intent, no owner", "event": "intent.high_trigger", "position": 30, "exclusive": True, "filters": {"owner": "none"}, "space": "high_intent", "send_email": True, "recipients": {"reviewers": True}, "tags": {"fallback": True}, "dedupe_hours": 336,
         "chat_template": HIGH_INTENT_CHAT, "email_subject": "High intent: {company} — {trigger}", "email_template": HIGH_INTENT_EMAIL},
        {"key": "high_intent_alert", "name": "High-intent alert", "event": "intent.high_trigger", "position": 40, "exclusive": True, "filters": {"owner": "has"}, "space": "high_intent", "send_email": True, "recipients": {"owner": True}, "tags": {"owner": True}, "dedupe_hours": 336, "followup_hours": 48,
         "chat_template": HIGH_INTENT_CHAT, "email_subject": "High intent: {company} — {trigger}", "email_template": HIGH_INTENT_EMAIL},
        {"key": "demos_tomorrow", "name": "Demos tomorrow digest", "event": "demos.digest", "position": 50, "space": "demos_tomorrow", "schedule": {"time": "18:00", "timezone": "Asia/Kolkata", "weekday": 0}},
        {"key": "pre_event_list", "name": "Pre-event list", "event": "event.pre_alert", "position": 60, "space": "high_intent", "send_email": True, "recipients": {"attendees": True},
         "chat_template": PRE_EVENT_TEXT, "email_subject": "{event} in {days} days: who's taking part", "email_template": PRE_EVENT_TEXT},
        {"key": "research_ready", "name": "Research ready", "event": "research.ready", "position": 70, "send_email": True, "recipients": {"reviewers": True},
         "email_subject": "Research ready: {section}, {total} waiting", "email_template": "{why}\n{counts}"},
        {"key": "run_failed_or_short", "name": "Sourcing run failed or short", "event": "run.problem", "position": 80, "filters": {"qualified_below": 12}, "send_email": True, "recipients": {"reviewers": True, "exclude": [RAKESH, DEEPAK]},
         "email_subject": "Sourcing run {problem}: {motion}", "email_template": "The {motion} run {problem}: {qualified} found of a target of {target}.\nError: {error}"},
        {"key": "run_issues", "name": "Sourcing run issues", "event": "run.issues", "position": 90, "send_email": True, "recipients": {"emails": [RAKESH, DEEPAK]},
         "email_subject": "Sourcing issues: {motion} run {run_id}", "email_template": "The run finished, and reported these along the way:\n{issues}\nStudio execution: {execution_url}"},
        {"key": "backlog_below_floor", "name": "Backlog below floor", "event": "backlog.below_floor", "position": 100, "send_email": True, "recipients": {"emails": people}, "schedule": {"time": "08:00", "timezone": "America/Los_Angeles", "weekday": 0},
         "email_subject": "Account Backlog below its floor: {unassigned} of {floor}", "email_template": "The unassigned sales backlog is at {unassigned}, under the floor of {floor}."},
        {"key": "watchtower_calibration", "name": "Watchtower calibration", "event": "salesnav.calibration", "position": 110, "send_email": True, "recipients": {"emails": [RAKESH]},
         "email_subject": "Watchtower calibration from {person}", "email_template": "{person}'s extension sent its calibration. Review it, then turn their saves on in Agents & Workflows."},
    ]


def _uuid(name: str, *args, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), *args, **kwargs)


def _first_named(connection, first: str) -> str | None:
    return connection.execute(sa.text("SELECT lower(email) FROM users WHERE is_active AND lower(split_part(name, ' ', 1)) = :first ORDER BY email LIMIT 1"), {"first": first}).scalar()


def upgrade() -> None:
    op.add_column("sourcing_accounts", sa.Column("resubmitted_at", sa.DateTime(), nullable=True))
    op.create_table(
        "notification_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("fallback_emails", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("sales_reviewers", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("partner_reviewers", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("sender_mailbox", sa.String(), nullable=True),
        sa.Column("chat_user_ids", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("state", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "notification_chat_spaces",
        _uuid("id", primary_key=True),
        sa.Column("key", sa.String(), nullable=True, unique=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("webhook_sealed", sa.Text(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "notification_rules",
        _uuid("id", primary_key=True),
        sa.Column("key", sa.String(), nullable=True, unique=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("event", sa.String(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("position", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("exclusive", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("filters", postgresql.JSONB(), nullable=False, server_default="{}"),
        _uuid("chat_space_id", sa.ForeignKey("notification_chat_spaces.id", ondelete="SET NULL"), nullable=True),
        sa.Column("send_email", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("recipients", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("tags", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("timing", sa.String(8), nullable=False, server_default="instant"),
        sa.Column("schedule", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("dedupe_hours", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("followup_hours", sa.Integer(), nullable=True),
        sa.Column("chat_template", sa.Text(), nullable=False, server_default=""),
        sa.Column("email_subject", sa.Text(), nullable=False, server_default=""),
        sa.Column("email_template", sa.Text(), nullable=False, server_default=""),
        sa.Column("last_run_on", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("timing IN ('instant', 'digest')", name="ck_notification_rules_timing"),
    )
    op.create_index("ix_notification_rules_event", "notification_rules", ["event", "position"])
    op.create_table(
        "notification_sends",
        _uuid("id", primary_key=True),
        _uuid("rule_id", sa.ForeignKey("notification_rules.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rule_name", sa.String(), nullable=False, server_default=""),
        sa.Column("event", sa.String(), nullable=False),
        sa.Column("channel", sa.String(8), nullable=False),
        _uuid("chat_space_id", sa.ForeignKey("notification_chat_spaces.id", ondelete="SET NULL"), nullable=True),
        sa.Column("recipients", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("html", sa.Text(), nullable=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("dedupe_key", sa.String(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("followup_due_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("channel IN ('chat', 'email')", name="ck_notification_sends_channel"),
        sa.CheckConstraint("status IN ('pending', 'sending', 'waiting', 'sent', 'failed', 'skipped', 'deduped', 'in_digest')", name="ck_notification_sends_status"),
    )
    op.create_index("ix_notification_sends_pending", "notification_sends", ["created_at"], postgresql_where=sa.text("status = 'pending'"))
    op.create_index("ix_notification_sends_dedupe", "notification_sends", ["rule_id", "dedupe_key", "created_at"])
    op.create_index("ix_notification_sends_followup", "notification_sends", ["followup_due_at"], postgresql_where=sa.text("followup_due_at IS NOT NULL"))
    op.create_index("ix_notification_sends_recent", "notification_sends", ["created_at"])

    connection = op.get_bind()
    annie = _first_named(connection, "annie") or "annie@beacon.li"
    john = _first_named(connection, "john")
    shahrukh = _first_named(connection, "shahrukh")
    connection.execute(
        sa.text("INSERT INTO notification_settings (id, fallback_emails, sales_reviewers, partner_reviewers) VALUES (1, CAST(:fallback AS jsonb), CAST(:sales AS jsonb), CAST(:partner AS jsonb))"),
        {"fallback": json.dumps([email for email in (RAKESH, john, annie) if email]), "sales": json.dumps([annie]), "partner": json.dumps([shahrukh] if shahrukh else [])},
    )
    spaces = {"high_intent": uuid.uuid4(), "demos_tomorrow": uuid.uuid4()}
    for key, name in (("high_intent", "High Intent Leads"), ("demos_tomorrow", "Demos tomorrow")):
        connection.execute(sa.text("INSERT INTO notification_chat_spaces (id, key, name) VALUES (:id, :key, :name)"), {"id": spaces[key], "key": key, "name": name})
    for rule in _rules(annie, john):
        connection.execute(
            sa.text(
                "INSERT INTO notification_rules (id, key, name, event, position, exclusive, filters, chat_space_id, send_email, recipients, tags, schedule, dedupe_hours, followup_hours, chat_template, email_subject, email_template) "
                "VALUES (:id, :key, :name, :event, :position, :exclusive, CAST(:filters AS jsonb), :space, :send_email, CAST(:recipients AS jsonb), CAST(:tags AS jsonb), CAST(:schedule AS jsonb), :dedupe_hours, :followup_hours, :chat_template, :email_subject, :email_template)"
            ),
            {
                "id": uuid.uuid4(), "key": rule["key"], "name": rule["name"], "event": rule["event"], "position": rule["position"], "exclusive": rule.get("exclusive", False), "filters": json.dumps(rule.get("filters", {})), "space": spaces.get(rule.get("space", "")),
                "send_email": rule.get("send_email", False), "recipients": json.dumps(rule.get("recipients", {})), "tags": json.dumps(rule.get("tags", {})), "schedule": json.dumps(rule.get("schedule", {"time": "09:00", "timezone": "America/Los_Angeles", "weekday": 0})),
                "dedupe_hours": rule.get("dedupe_hours", 0), "followup_hours": rule.get("followup_hours"), "chat_template": rule.get("chat_template", ""), "email_subject": rule.get("email_subject", ""), "email_template": rule.get("email_template", ""),
            },
        )  # fmt: skip


def downgrade() -> None:
    op.drop_column("sourcing_accounts", "resubmitted_at")
    op.drop_table("notification_sends")
    op.drop_table("notification_rules")
    op.drop_table("notification_chat_spaces")
    op.drop_table("notification_settings")
