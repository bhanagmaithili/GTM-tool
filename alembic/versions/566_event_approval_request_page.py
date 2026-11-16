"""Event approval requests get their own page (event finance approvals, phase 3): a vendor, one activity history, linked documents, and the email rule (OFF).

Revision ID: 566
Revises: 560, 561
Create Date: 2026-11-16

The number is a placeholder until Build renumbers it onto its train. ``down_revision`` merges the two phase heads (560 on phase 1, 561 on phase 2),
so the chain is single-headed on this branch. Idempotent and reversible. Nothing is backfilled: old comments stay in event_approval_decisions and
the request page merges both lists. Every new table carries ``workspace`` (default 'sales'). The notification rule is seeded ENABLED because the real
gate is the event setting ``approval_email_enabled`` (default false): with it off the code never asks the rule to send anything.
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "566"
down_revision = ("560", "561")
branch_labels = None
depends_on = None

EVENT = "events.approval"
KEY = "event_approval_request"
SUBJECT = "{headline} {event}{for_amount}"
BODY = (
    "{what_happened}\n"
    "What for: {purpose}\n"
    "Event: {event}, {date}\n"
    "Amount: {amount}\n"
    "Vendor: {vendor}\n"
    "Latest: {latest}\n"
    "Still needed: {still_needed}\n"
    "Open the request page to approve, reject or ask for more information. Nothing is decided from this email."
)


def upgrade() -> None:
    op.execute("ALTER TABLE event_approvals ADD COLUMN IF NOT EXISTS vendor TEXT")
    op.execute(
        "CREATE TABLE IF NOT EXISTS event_approval_activity ("
        "id UUID PRIMARY KEY, approval_id UUID NOT NULL REFERENCES event_approvals(id) ON DELETE CASCADE, event_id UUID NOT NULL REFERENCES events(id) ON DELETE CASCADE, "
        "kind VARCHAR(16) NOT NULL, text TEXT, ref JSONB, by_id UUID REFERENCES users(id) ON DELETE SET NULL, at TIMESTAMP NOT NULL DEFAULT now(), workspace VARCHAR NOT NULL DEFAULT 'sales')"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_event_approval_activity_approval_id ON event_approval_activity (approval_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_event_approval_activity_event_id ON event_approval_activity (event_id)")
    op.execute(
        "CREATE TABLE IF NOT EXISTS event_approval_documents ("
        "id UUID PRIMARY KEY, approval_id UUID NOT NULL REFERENCES event_approvals(id) ON DELETE CASCADE, document_id UUID NOT NULL REFERENCES event_documents(id) ON DELETE CASCADE, "
        "linked_by_id UUID REFERENCES users(id) ON DELETE SET NULL, at TIMESTAMP NOT NULL DEFAULT now(), workspace VARCHAR NOT NULL DEFAULT 'sales', "
        "CONSTRAINT uq_event_approval_documents_pair UNIQUE (approval_id, document_id))"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_event_approval_documents_approval_id ON event_approval_documents (approval_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_event_approval_documents_document_id ON event_approval_documents (document_id)")
    op.get_bind().execute(
        sa.text(
            "INSERT INTO notification_rules (id, key, name, event, enabled, position, filters, send_email, recipients, tags, timing, schedule, dedupe_hours, chat_template, email_subject, email_template) "
            "VALUES (:id, :key, 'Event approval request', :event, true, 120, CAST('{}' AS jsonb), true, CAST(:recipients AS jsonb), CAST('{}' AS jsonb), 'instant', CAST('{}' AS jsonb), 0, '', :subject, :body) "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"id": uuid.uuid4(), "key": KEY, "event": EVENT, "recipients": '{"approvers": true, "copied": true}', "subject": SUBJECT, "body": BODY},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM notification_rules WHERE key = :key"), {"key": KEY})
    op.execute("DROP TABLE IF EXISTS event_approval_documents")
    op.execute("DROP TABLE IF EXISTS event_approval_activity")
    op.execute("ALTER TABLE event_approvals DROP COLUMN IF EXISTS vendor")
