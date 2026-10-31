"""The migration's Studio jobs (spec 31.8 to 31.10): Agency accounts waiting for Annie, and an email when the credit guards stop a job.

Revision ID: 198
Revises: 197
Create Date: 2026-10-31
"""
import json
import uuid

import sqlalchemy as sa
from alembic import op

revision = "198"
down_revision = "197"
branch_labels = None
depends_on = None

STATUSES = ("researching", "pending_review", "approved", "ignored", "rework_requested", "resubmitted", "backlog", "assigned", "snoozed", "dismissed")
BODY = """{job} stopped, and nothing new will be queued until it's restarted from Settings → Migration.

{reason}
{url}"""


def _status_check(statuses: tuple[str, ...]) -> None:
    connection = op.get_bind()
    name = connection.execute(sa.text("SELECT conname FROM pg_constraint WHERE conrelid = 'sourcing_accounts'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%pending_review%'")).scalar()
    if name:
        op.drop_constraint(name, "sourcing_accounts", type_="check")
    allowed = ", ".join(f"'{status}'" for status in statuses)
    op.create_check_constraint("ck_sourcing_accounts_status", "sourcing_accounts", f"status IN ({allowed})")


def upgrade() -> None:
    _status_check((*STATUSES, "agency_review"))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO notification_rules (id, key, name, event, position, send_email, recipients, dedupe_hours, email_subject, email_template) "
            "VALUES (:id, 'migration_stopped', 'A migration job stopped', 'migration.stopped', 170, true, CAST(:recipients AS jsonb), 0, 'A migration job stopped: {job}', :template)"
        ),
        {"id": uuid.uuid4(), "recipients": json.dumps({"emails": ["rakesh@beacon.li", "dk@beacon.li"]}), "template": BODY},
    )


def downgrade() -> None:
    op.execute("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key = 'migration_stopped')")
    op.execute("DELETE FROM notification_rules WHERE key = 'migration_stopped'")
    op.get_bind().execute(sa.text("UPDATE sourcing_accounts SET status = 'pending_review' WHERE status = 'agency_review'"))
    op.drop_constraint("ck_sourcing_accounts_status", "sourcing_accounts", type_="check")
    allowed = ", ".join(f"'{status}'" for status in STATUSES)
    op.create_check_constraint("ck_sourcing_accounts_status", "sourcing_accounts", f"status IN ({allowed})")
