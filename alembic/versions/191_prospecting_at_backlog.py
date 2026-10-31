"""Contacts ready before assignment (spec section 20), and a Sales Navigator save cap per AE (spec v2.0).

``do_not_contact`` is filled from the three places it has lived until now, so nothing that was stopped starts again.
Accounts already in the backlog are marked as asked: the one-off backfill reaches them at its own pace, rather than all
of them starting the moment this lands.

Revision ID: 191
Revises: 190
Create Date: 2026-10-31
"""
import json
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "191"
down_revision = "190"
branch_labels = None
depends_on = None

THIN_EMAIL = """Prospecting has finished on {company}, and it isn't ready for a rep yet.
Ready contacts: {ready}
Still needs: {missing}
Waiting for your review: {pending}
Notes: {notes}
Open in CRM: {url}"""

REVIEW_EMAIL = """{total} contacts are waiting for your review in {section}.
{accounts}
Open in CRM: {url}"""

RULES = (
    {
        "key": "contacts_thin", "name": "Thin account", "event": "contacts.thin", "position": 120, "recipients": {"reviewers": True},
        "schedule": {"time": "09:00", "weekday": 0, "timezone": "America/Los_Angeles"}, "dedupe_hours": 168, "email_subject": "Thin account: {company}", "email_template": THIN_EMAIL,
    },
    {
        "key": "contacts_to_review", "name": "Contacts to review", "event": "contacts.to_review", "position": 130, "recipients": {"reviewers": True},
        "schedule": {"time": "09:00", "weekday": 0, "timezone": "America/Los_Angeles"}, "dedupe_hours": 0, "email_subject": "Contacts to review: {total} in {section}", "email_template": REVIEW_EMAIL,
    },
)  # fmt: skip


def upgrade() -> None:
    for column in (
        sa.Column("buying_role", sa.String(24), nullable=True),
        sa.Column("persona_match", sa.String(12), nullable=True),
        sa.Column("prospect_status", sa.String(16), nullable=True),
        sa.Column("email_grade", sa.String(2), nullable=True),
        sa.Column("email_source", sa.String(32), nullable=True),
        sa.Column("email_status", sa.String(12), nullable=False, server_default="unknown"),
        sa.Column("phone_type", sa.String(12), nullable=True),
        sa.Column("phone_source", sa.String(32), nullable=True),
        sa.Column("phone_status", sa.String(12), nullable=False, server_default="unknown"),
        sa.Column("role_verified_at", sa.DateTime(), nullable=True),
        sa.Column("prospected_at", sa.DateTime(), nullable=True),
        sa.Column("prospect_run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("studio_run_log.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("why_this_person", sa.Text(), nullable=True),
        sa.Column("evidence_url", sa.Text(), nullable=True),
        sa.Column("do_not_contact", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("do_not_contact_reason", sa.Text(), nullable=True),
        sa.Column("do_not_contact_at", sa.DateTime(), nullable=True),
        sa.Column("prospect_suppressed_until", sa.Date(), nullable=True),
    ):
        op.add_column("contacts", column)
    op.create_index("ix_contacts_company_prospect_status", "contacts", ["company_id", "prospect_status"], postgresql_where=sa.text("prospect_status IS NOT NULL"))
    op.create_index("ix_contacts_do_not_contact", "contacts", ["company_id"], postgresql_where=sa.text("do_not_contact"))
    op.execute(
        """
        UPDATE contacts SET
            do_not_contact = true,
            do_not_contact_at = now() AT TIME ZONE 'utc',
            do_not_contact_reason = CASE
                WHEN lower(coalesce(call_disposition, '')) = 'do_not_contact_dnc' THEN 'Call disposition: do not contact'
                WHEN lower(coalesce(account_status, '')) = 'dnd' THEN 'Marked do not disturb'
                ELSE 'Unsubscribed'
            END
        WHERE lower(coalesce(call_disposition, '')) = 'do_not_contact_dnc'
           OR lower(coalesce(account_status, '')) = 'dnd'
           OR lower(coalesce(sequence_status, '')) = 'unsubscribed'
           OR lower(coalesce(instantly_status, '')) = 'unsubscribed'
        """
    )
    op.execute("UPDATE contacts SET email_status = 'bounced' WHERE lower(coalesce(sequence_status, '')) = 'bounced' OR lower(coalesce(instantly_status, '')) = 'bounced'")

    op.add_column("companies", sa.Column("prospected_at", sa.DateTime(), nullable=True))
    op.add_column("companies", sa.Column("prospect_state", sa.String(12), nullable=True))
    op.add_column("companies", sa.Column("prospect_missing_roles", postgresql.JSONB(), nullable=True))
    op.add_column("companies", sa.Column("prospect_notes", sa.Text(), nullable=True))
    op.add_column("companies", sa.Column("prospect_error", sa.Text(), nullable=True))

    op.add_column("sourcing_accounts", sa.Column("prospect_requested_at", sa.DateTime(), nullable=True))
    op.execute("UPDATE sourcing_accounts SET prospect_requested_at = now() AT TIME ZONE 'utc' WHERE status IN ('approved', 'backlog', 'snoozed', 'assigned', 'dismissed')")

    op.add_column("salesnav_people", sa.Column("save_cap", sa.Integer(), nullable=True))
    op.execute("UPDATE sourcing_settings SET salesnav = jsonb_set(salesnav, '{save_cap}', '50') WHERE salesnav ->> 'save_cap' = '10'")

    connection = op.get_bind()
    connection.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('prospecting', 'workflow', NULL, true, '') ON CONFLICT (key) DO NOTHING"))
    for rule in RULES:
        connection.execute(
            sa.text(
                "INSERT INTO notification_rules (id, key, name, event, position, send_email, recipients, schedule, dedupe_hours, email_subject, email_template) "
                "VALUES (:id, :key, :name, :event, :position, true, CAST(:recipients AS jsonb), CAST(:schedule AS jsonb), :dedupe_hours, :email_subject, :email_template)"
            ),
            {**rule, "id": uuid.uuid4(), "recipients": json.dumps(rule["recipients"]), "schedule": json.dumps(rule["schedule"])},
        )


def downgrade() -> None:
    op.execute("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key IN ('contacts_thin', 'contacts_to_review'))")
    op.execute("DELETE FROM notification_rules WHERE key IN ('contacts_thin', 'contacts_to_review')")
    op.execute("DELETE FROM studio_job_slots WHERE key = 'prospecting'")
    op.drop_column("salesnav_people", "save_cap")
    op.drop_column("sourcing_accounts", "prospect_requested_at")
    for name in ("prospect_error", "prospect_notes", "prospect_missing_roles", "prospect_state", "prospected_at"):
        op.drop_column("companies", name)
    op.drop_index("ix_contacts_do_not_contact", table_name="contacts")
    op.drop_index("ix_contacts_company_prospect_status", table_name="contacts")
    for name in (
        "prospect_suppressed_until", "do_not_contact_at", "do_not_contact_reason", "do_not_contact", "evidence_url", "why_this_person", "rank", "prospect_run_id", "prospected_at", "role_verified_at",
        "phone_status", "phone_source", "phone_type", "email_status", "email_source", "email_grade", "prospect_status", "persona_match", "buying_role",
    ):  # fmt: skip
        op.drop_column("contacts", name)
