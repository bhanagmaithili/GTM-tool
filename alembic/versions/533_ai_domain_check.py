"""Check email domains with AI before flagging (R25, 15 Nov 2026): the answers table, the email.domain_fit slot (off), and a What's new row.

Revision ID: 533
Revises: 532
Create Date: 2026-11-15

Build: re-parent in landing order (another branch takes 521; this one was cut on 520).
Nothing runs after this migration: the switch in Settings > Outreach is off, and the slot is off with no agent ID. No person or account is touched.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "533"
down_revision = "532"
branch_labels = None
depends_on = None

VERSION = "v5.24-ai-domains"
_REP = "An email on a domain that isn't the account's own is flagged as 'at another company'. An AI check can now look first at whether that domain is plausibly the same organisation (an alias, an old or new brand, a parent or a subsidiary), so fewer real addresses are flagged. When it does not accept a domain, the flag stays and shows the AI's reason. Your own choices (send anyway, skip) and a bounce are never changed by it. It is off until an admin turns it on."
_ADMIN = "Settings > Outreach has a new switch, 'Check email domains with AI before flagging'. It is OFF until you turn it on, and it needs the Studio agent (job email.domain_fit) set up first. With it on, a domain the AI accepts for an account stops flagging its people and shows on the account's Website row as 'Accepted by AI' with the reason; anyone who can edit the account can remove it with the X, and a removed domain is never accepted again. A domain it does not accept stays flagged with its reason. Personal mail and another account's domain are never accepted. At most 200 company and domain pairs are checked an hour, and the card shows checks, accepted and flagged for the last 24 hours."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-ai-domain-check": ["ae", "sdr", "partner"], "admin-ai-domain-check": ["admin"]}


def upgrade() -> None:
    op.create_table(
        "accepted_email_domains",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("verdict", sa.String(16)),
        sa.Column("confidence", sa.String(8)),
        sa.Column("reason", sa.Text),
        sa.Column("relation", sa.String(16)),
        sa.Column("asked_at", sa.DateTime),
        sa.Column("answered_at", sa.DateTime),
        sa.Column("run_id", postgresql.UUID(as_uuid=True)),
        sa.Column("removed_at", sa.DateTime),
        sa.Column("removed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("domains_hash", sa.String(32)),
        sa.UniqueConstraint("company_id", "domain", name="uq_accepted_email_domains_pair"),
    )
    op.create_index("ix_accepted_email_domains_company_id", "accepted_email_domains", ["company_id"])
    op.create_index("ix_accepted_email_domains_asked_at", "accepted_email_domains", ["asked_at"])
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('email.domain_fit', 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"))
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'An AI check before an email is flagged', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key = 'email.domain_fit'"))
    op.drop_table("accepted_email_domains")
