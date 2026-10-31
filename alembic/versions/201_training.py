"""Training simulations (spec section 32): releases and their What's new notes, who's seen them, and how each person got on.

Revision ID: 201
Revises: 200
Create Date: 2026-10-31
"""
import json
import uuid
from datetime import date, datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "201"
down_revision = "200"
branch_labels = None
depends_on = None

GO_LIVE = {
    "annie-sourcing-review": ["annie"], "annie-backlog-contacts": ["annie"], "rep-dashboard-intent": ["ae", "sdr"], "rep-stage-change-note": ["ae"], "rep-review-send": ["ae", "sdr"], "rep-replies": ["ae", "sdr"],
    "rep-campaign-pause": ["ae", "sdr"], "rep-calling": ["ae", "sdr"], "rep-prospect-engagement": ["ae", "sdr"], "rep-linkedin-setup": ["ae", "sdr"], "rep-inbox-status": ["ae", "sdr"], "rep-watchtower": ["ae"], "admin-settings": ["admin"],
}  # fmt: skip
NOTES = {
    "annie": "Account Research and the Account Backlog are where sourced accounts and their contacts now wait for you. Two short simulations show what to look for and what each choice does.",
    "ae": "You now start the week from your dashboard and Review & send: every campaign step is a draft you approve, and intent alerts tell you why an account matters now. Each simulation takes a few minutes and nothing in it is real.",
    "sdr": "Your campaigns, replies and calls now come through Review & send and your dashboard. Every step is a draft you approve. Each simulation takes a few minutes and nothing in it is real.",
    "admin": "Settings has new pages for Agents & Workflows, Notifications, credit guards and the migration. One simulation walks through them.",
}
DIGEST = """Who still has required training to do.
{people}
{url}"""


def upgrade() -> None:
    op.create_table(
        "release",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("version", sa.String(16), nullable=False, unique=True),
        sa.Column("released_at", sa.DateTime(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("notes_by_persona", JSONB(), nullable=False, server_default="{}"),
        sa.Column("simulation_ids", JSONB(), nullable=False, server_default="[]"),
        # Which personas each simulation is for, so a release only asks someone for theirs.
        sa.Column("simulation_personas", JSONB(), nullable=False, server_default="{}"),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("required_by", sa.Date(), nullable=True),
    )
    op.create_table(
        "release_seen",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("release_id", UUID(as_uuid=True), sa.ForeignKey("release.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("later_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_shown_at", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "training_progress",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("simulation_id", sa.String(64), nullable=False),
        sa.Column("simulation_version", sa.String(16), nullable=False),
        sa.Column("mode", sa.String(12), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("steps_completed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("branches_tried", JSONB(), nullable=False, server_default="[]"),
        # By step, so the report can say which ones trip people up.
        sa.Column("wrong_clicks", JSONB(), nullable=False, server_default="{}"),
        sa.CheckConstraint("mode IN ('show_me', 'let_me_try')", name="ck_training_progress_mode"),
    )
    op.create_index("ix_training_progress_user", "training_progress", ["user_id", "simulation_id"])
    connection = op.get_bind()
    connection.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required, required_by) "
            "VALUES (:id, 'v2.4', :at, 'Go-live: the new dashboard and campaigns', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), true, :by)"
        ),
        {"id": uuid.uuid4(), "at": datetime(2026, 11, 1), "notes": json.dumps(NOTES), "ids": json.dumps(list(GO_LIVE)), "personas": json.dumps(GO_LIVE), "by": date(2026, 11, 2)},
    )
    john = connection.execute(sa.text("SELECT email FROM users WHERE is_active AND lower(name) LIKE 'john%' ORDER BY email LIMIT 1")).scalar()
    connection.execute(
        sa.text(
            "INSERT INTO notification_rules (id, key, name, event, position, send_email, recipients, schedule, dedupe_hours, email_subject, email_template) "
            "VALUES (:id, 'training_outstanding', 'Training still to do', 'training.outstanding', 180, true, CAST(:recipients AS jsonb), CAST(:schedule AS jsonb), 0, 'Training still to do', :template)"
        ),
        {"id": uuid.uuid4(), "recipients": json.dumps({"emails": [email for email in ("rakesh@beacon.li", john) if email]}), "schedule": json.dumps({"time": "08:00", "timezone": "America/Los_Angeles", "weekday": 0}), "template": DIGEST},
    )


def downgrade() -> None:
    op.execute("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key = 'training_outstanding')")
    op.execute("DELETE FROM notification_rules WHERE key = 'training_outstanding'")
    op.drop_table("training_progress")
    op.drop_table("release_seen")
    op.drop_table("release")
