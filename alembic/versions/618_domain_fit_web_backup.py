"""AI domain check: the web look as a backup for unsure pairs only (R25; Rakesh, 16 Nov 2026). A second slot, seeded OFF, and a What's new row.

Revision ID: 618
Revises: 617
Create Date: 2026-11-16

Two nullable columns on accepted_email_domains (where the answer came from, and when the backup was asked), the slot email.domain_fit_web with no
agent id and switched off, and a What's new row for admins. No existing row is changed. The number is a placeholder: Build re-parents it onto its
train (down_revision is main's head when this was written). Idempotent for the rows.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "618"
down_revision = "617"
branch_labels = None
depends_on = None

VERSION = "v5.48-domainweb"
_NOTES = {"admin": "The AI check of email domains can now use a web look as a backup. The first agent still answers every company and domain pair with no web search. Only a pair it could not decide ('unsure') is sent once to a second agent that may search the web, at most two searches a pair. It is OFF until its Studio agent is set up and switched on in Settings > Agents & Workflows (job email.domain_fit_web), and it only runs while 'Check email domains with AI before flagging' is on. At most 60 pairs an hour go to the web agent. The accept rule is unchanged: plausible with high or medium confidence stops the flag, anything else stays flagged with the reason; a person's removal still wins."}
_SIMULATIONS = {"admin-domain-web-backup": ["admin"]}


def upgrade() -> None:
    op.add_column("accepted_email_domains", sa.Column("source", sa.String(16)))
    op.add_column("accepted_email_domains", sa.Column("web_asked_at", sa.DateTime))
    op.create_index("ix_accepted_email_domains_web_asked_at", "accepted_email_domains", ["web_asked_at"])
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('email.domain_fit_web', 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"))
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'AI domain check: web look as a backup', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key = 'email.domain_fit_web'"))
    op.drop_index("ix_accepted_email_domains_web_asked_at", table_name="accepted_email_domains")
    op.drop_column("accepted_email_domains", "web_asked_at")
    op.drop_column("accepted_email_domains", "source")
