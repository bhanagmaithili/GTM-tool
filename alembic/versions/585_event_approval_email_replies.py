"""Event approval emails carry a reference, and an emailed reply is kept once (event finance approvals, phase 3c).

Revision ID: 585
Revises: 584
Create Date: 2026-11-16

The number is a placeholder until Build renumbers it onto its train. Idempotent and reversible.
- One partial unique index on event_approval_activity (the mail message id of a captured reply), so reading a mailbox twice adds nothing.
- The seeded notification rule "Event approval request" gets the reference ``{ref}`` ([Approval #xxxxxxxx]) in its subject and a footer line in its body,
  but only when its text is still exactly what phase 3 seeded: an admin's edited wording is left alone (the reference can be added by hand; replies
  to an email without it are simply not matched). With the email switch off nothing is sent anyway.
"""
import sqlalchemy as sa
from alembic import op

revision = "585"
down_revision = "584"
branch_labels = None
depends_on = None

KEY = "event_approval_request"
OLD_SUBJECT = "{headline} {event}{for_amount}"
NEW_SUBJECT = OLD_SUBJECT + " {ref}"
FOOTER = "\nReference: {ref}"


def upgrade() -> None:
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_event_approval_activity_email_reply ON event_approval_activity ((ref->>'message_id')) WHERE kind = 'email_reply'")
    bind = op.get_bind()
    bind.execute(sa.text("UPDATE notification_rules SET email_subject = :new WHERE key = :key AND email_subject = :old"), {"new": NEW_SUBJECT, "old": OLD_SUBJECT, "key": KEY})
    bind.execute(
        sa.text("UPDATE notification_rules SET email_template = email_template || :footer WHERE key = :key AND email_template LIKE '%Nothing is decided from this email.' AND email_template NOT LIKE '%{ref}%'"),
        {"footer": FOOTER, "key": KEY},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("UPDATE notification_rules SET email_subject = :old WHERE key = :key AND email_subject = :new"), {"new": NEW_SUBJECT, "old": OLD_SUBJECT, "key": KEY})
    bind.execute(
        sa.text("UPDATE notification_rules SET email_template = left(email_template, length(email_template) - :n) WHERE key = :key AND email_template LIKE '%Nothing is decided from this email.' || :footer"),
        {"n": len(FOOTER), "footer": FOOTER, "key": KEY},
    )
    op.execute("DROP INDEX IF EXISTS uq_event_approval_activity_email_reply")
