"""Deal P0 batch (Rakesh, 4 Nov): calendar moves count as the rep's, emails clear what they complete with proof, and What's new.

Revision ID: 277
Revises: 284
Create Date: 2026-11-04

- meetings.rep_moved_at, we_accepted: when our side last acted on an invite (set or moved a meeting we organise, accepted
  theirs or their proposed time), for engagement (app/services/calendar_sync.py, gtm/modules/engagement/rules.py). Filled by
  the calendar sync from here on; nothing is backfilled.
- deal_cycle_drafts.cleared_by_activity_id, deal_commitment.done_activity_id, deal_cycle_reminders.resolved_by_activity_id and
  resolved_reason: the email that did a draft's, a commitment's or a reminder's job (gtm/modules/dealcycle/emails.py). What was
  open before is cleared only by gtm/tools/clear_done_by_email.py --apply, on Rakesh's word.
- The What's new row, with its simulation.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "277"
down_revision = "284"
branch_labels = None
depends_on = None

VERSION = "v4.34-deal-p0"
_REP = (
    "Deals move with you. More filters > Activity now has Engaged, Gone quiet, Chasing and Cooling. Accepting a buyer's proposed time "
    "or their invite in your calendar counts as your move, so the deal stops showing Waiting on us. The deal note's next best action is "
    "at the top of Overview, beside Next step. An email you send or get now clears the deal-cycle reminder or draft it completes, and "
    "keeps the email as proof (a draft cleared that way can be reopened in one click). And MEDDPICC: an item with notes but no level "
    "asks you to set one, Beacon AI now reads what the CRM filled in from calls and emails, each item shows Beacon AI's reason and "
    "when it read the notes, and a read that was cut off is asked again, so the move to Demo done isn't held for nothing."
)
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _REP}
_SIMULATIONS = {"deal-moves-with-you": ["ae", "sdr", "admin"]}
_STATUSES = "'draft', 'needs_pricing', 'approved', 'sending', 'sent', 'skipped', 'failed'"  # as 203 made them


def upgrade() -> None:
    op.add_column("meetings", sa.Column("rep_moved_at", sa.DateTime(), nullable=True))
    op.add_column("meetings", sa.Column("we_accepted", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("deal_cycle_drafts", sa.Column("cleared_by_activity_id", UUID(as_uuid=True), nullable=True))
    op.drop_constraint("ck_deal_cycle_drafts_status", "deal_cycle_drafts", type_="check")
    op.create_check_constraint("ck_deal_cycle_drafts_status", "deal_cycle_drafts", f"status IN ({_STATUSES}, 'sent_gmail')")
    op.add_column("deal_commitment", sa.Column("done_activity_id", UUID(as_uuid=True), nullable=True))
    op.add_column("deal_cycle_reminders", sa.Column("resolved_by_activity_id", UUID(as_uuid=True), nullable=True))
    op.add_column("deal_cycle_reminders", sa.Column("resolved_reason", sa.String(32), nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Deals move with you', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    # A draft an email took as done goes back to waiting: the status means nothing without its column.
    op.execute("UPDATE deal_cycle_drafts SET status = 'draft' WHERE status = 'sent_gmail'")
    op.drop_constraint("ck_deal_cycle_drafts_status", "deal_cycle_drafts", type_="check")
    op.create_check_constraint("ck_deal_cycle_drafts_status", "deal_cycle_drafts", f"status IN ({_STATUSES})")
    op.drop_column("deal_cycle_reminders", "resolved_reason")
    op.drop_column("deal_cycle_reminders", "resolved_by_activity_id")
    op.drop_column("deal_commitment", "done_activity_id")
    op.drop_column("deal_cycle_drafts", "cleared_by_activity_id")
    op.drop_column("meetings", "we_accepted")
    op.drop_column("meetings", "rep_moved_at")
