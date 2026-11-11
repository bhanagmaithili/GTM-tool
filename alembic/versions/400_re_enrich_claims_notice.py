"""Re-enrich claims per person, the missing-data email rule, and What's new (12 Nov).

Revision ID: 400
Revises: 398
Create Date: 2026-11-12

Adds re_enrich_claims (one running claim per person by a partial unique index), the notification rule for the "campaign's people are missing data" email, and a What's new row.
Number and parent from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "400"
down_revision = "399"
branch_labels = None
depends_on = None

VERSION = "v4.82-missnote"
_SEEN = "When people are added to a campaign and some have no phone, LinkedIn address or email, every admin now gets one email and one item on My Day for that campaign, with the counts and a link to its People tab, filtered to those people."
_ADMIN = _SEEN + " Re-enrich now claims each person, so two admins pressing it never look up the same person twice or spend credits twice; people already being looked up, looked up in the last 24 hours, or tried with nothing found in the last 14 days are skipped (with a Try again anyway option), and the confirm says who and when."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-missing-data-notice": ["admin"]}
_TEMPLATE = "People were added to {campaign} and some are missing data: {counts}.\n\nOpen the campaign's People tab to see them and re-enrich them."


def upgrade() -> None:
    op.create_table(
        "re_enrich_claims",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence_id", postgresql.UUID(as_uuid=True)),
        sa.Column("job_id", sa.String(40), nullable=False),
        sa.Column("claimed_by_id", postgresql.UUID(as_uuid=True)),
        sa.Column("claimed_by_name", sa.Text()),
        sa.Column("claimed_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("asked", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("forced", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("found", postgresql.JSONB()),
        sa.Column("still_missing", postgresql.JSONB()),
    )
    op.create_index("ix_re_enrich_claims_contact_id", "re_enrich_claims", ["contact_id"])
    op.create_index("ix_re_enrich_claims_sequence_id", "re_enrich_claims", ["sequence_id"])
    op.create_index("ix_re_enrich_claims_job_id", "re_enrich_claims", ["job_id"])
    op.create_index("ux_re_enrich_claims_active", "re_enrich_claims", ["contact_id"], unique=True, postgresql_where=sa.text("status = 'running'"))
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "INSERT INTO notification_rules (id, key, name, event, position, send_email, recipients, schedule, dedupe_hours, email_subject, email_template) "
            "VALUES (:id, 'campaign_missing_data', 'A campaign has people missing data', 'campaign.missing_data', 290, true, CAST(:recipients AS jsonb), CAST(:schedule AS jsonb), 24, :subject, :template) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "recipients": json.dumps({"owner": True}), "schedule": json.dumps({}), "subject": "{campaign}: people are missing data", "template": _TEMPLATE},
    )
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Missing data on a campaign: notices and no double spend', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key = 'campaign_missing_data')"))
    bind.execute(sa.text("DELETE FROM notification_rules WHERE key = 'campaign_missing_data'"))
    op.drop_table("re_enrich_claims")
