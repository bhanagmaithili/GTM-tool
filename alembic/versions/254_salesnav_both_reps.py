"""Sales Navigator signals reach both reps, and Sales Navigator sync waits for a Sales Navigator page (spec 48.6, 48.7).

Revision ID: 254
Revises: 252
Create Date: 2026-11-04

- engage_item gets signal_ref, the intent signal a Sales Navigator item is about, and post_ref may be empty for one. Each item is one
  rep's own. The one-per-post index becomes one per post where there's a post, and one per signal and rep where there's a signal.
- salesnav_people.salesnav_seen_at: when the rep's Watchtower first reported a Sales Navigator page. Until then their sync is off.
  Reps whose Sales Navigator has already sent signals have seen one, so last_sync_at fills it.
- What's new for AEs, SDRs and admins.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "254"
down_revision = "252"
branch_labels = None
depends_on = None

VERSION = "v4.29-sn-both"
_REPS = (
    "Sales Navigator signals now reach the account's AE and SDR alike, whoever's Sales Navigator caught them. When someone at your "
    "account posts, comments, changes job or is promoted, you each get your own item in Engage on LinkedIn on My day, with who it was, "
    "the post, why it matters and how to engage, and you each mark yours done. A lead saved or viewed shows on the account's signals only. "
    "High-intent alerts now reach both the AE and the SDR."
)
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS,
    "admin": (
        f"{_REPS} Sales Navigator sync now starts for a rep only once their Watchtower has seen a Sales Navigator page, so a rep who only "
        "sends on LinkedIn never sees a Sales Navigator error. Settings > Sales Navigator shows who hasn't been seen yet; your switch still turns anyone off."
    ),
}
_SIMULATIONS = {"rep-salesnav-both": ["ae", "sdr"]}


def upgrade() -> None:
    op.add_column("engage_item", sa.Column("signal_ref", UUID(as_uuid=True), sa.ForeignKey("intent_signal.id", ondelete="CASCADE"), nullable=True))
    op.alter_column("engage_item", "post_ref", nullable=True)
    op.create_check_constraint("ck_engage_item_post_or_signal", "engage_item", "post_ref IS NOT NULL OR signal_ref IS NOT NULL")
    op.execute("DROP INDEX uq_engage_item_post")
    op.execute("CREATE UNIQUE INDEX uq_engage_item_post ON engage_item (post_ref, company_id, user_id) NULLS NOT DISTINCT WHERE post_ref IS NOT NULL")
    op.execute("CREATE UNIQUE INDEX uq_engage_item_signal ON engage_item (signal_ref, user_id) WHERE signal_ref IS NOT NULL")
    op.add_column("salesnav_people", sa.Column("salesnav_seen_at", sa.DateTime(), nullable=True))
    op.execute("UPDATE salesnav_people SET salesnav_seen_at = last_sync_at WHERE last_sync_at IS NOT NULL")
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sales Navigator signals reach both of you', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) "
            "ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("salesnav_people", "salesnav_seen_at")
    op.execute("DELETE FROM engage_item WHERE post_ref IS NULL")
    op.execute("DROP INDEX uq_engage_item_signal")
    op.execute("DROP INDEX uq_engage_item_post")
    op.execute("CREATE UNIQUE INDEX uq_engage_item_post ON engage_item (post_ref, company_id, user_id) NULLS NOT DISTINCT")
    op.drop_constraint("ck_engage_item_post_or_signal", "engage_item", type_="check")
    op.alter_column("engage_item", "post_ref", nullable=False)
    op.drop_column("engage_item", "signal_ref")
