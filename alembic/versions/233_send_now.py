"""Send now, and What's new for delivery status, their time and Send now.

Revision ID: 233
Revises: 232
Create Date: 2026-11-03

New columns only (spec 43.3): who pressed Send now and when, on a step, on a queued LinkedIn item and on its tries. Nothing already
there changes. And one release row.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "233"
down_revision = "232"
branch_labels = None
depends_on = None

VERSION = "v4.3-delivery"
_REPS = (
    "What went out today, on My day, shows what's gone, what's queued and when, and what needs you. A send that fails is tried again up to three times, half an hour apart, "
    "and then waits for you: Retry, Do it by hand or Skip. Every place you approve or send shows the person's own time, in amber after hours there. "
    "Send now sends an approved email or LinkedIn step straight away, and asks first when it's after hours for them. Prospects has a Time zone filter and Working hours now."
)
# Spec 45, in the same release.
_OWNERS = (
    " A deal with no owner now takes its account's AE, and its SDR the account's SDR, when it's created, moves to a live stage, or the account's AE changes. "
    "One someone chose stays. A live deal nobody owns says \"No owner on this deal\", with Set owner for John and admins, in place of a greyed-out Ask for update."
)
# Spec 42, in the same release.
_WATCHTOWER = " Settings → Connections has a Watchtower card: whether it's running, which version you're on, and Download Watchtower, right on the card."
_NOTES = {
    "ae": _REPS + _OWNERS + _WATCHTOWER,
    "sdr": _REPS + _OWNERS + _WATCHTOWER,
    "admin": _REPS + " Settings → Outreach says whether reps can send now outside the person's hours." + _OWNERS + " Day review lists every live deal with no owner." + _WATCHTOWER
    + " Under LinkedIn sending, set the download's version and what's new beside its link, try the download, and make it the minimum in one click.",
}
# Review and send gained Their time and Send now; Set up Watchtower starts on the new card.
_SIMULATIONS = {"rep-review-send": ["ae", "sdr"], "rep-watchtower": ["ae", "sdr"]}


def upgrade() -> None:
    op.add_column("outreach_draft", sa.Column("send_now_at", sa.DateTime(), nullable=True))
    op.add_column("outreach_draft", sa.Column("send_now_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("linkedin_send_queue", sa.Column("send_now", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("linkedin_send_queue", sa.Column("send_now_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("send_attempt", sa.Column("override", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("send_attempt", sa.Column("pressed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'What went out, and Send now', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("send_attempt", "pressed_by")
    op.drop_column("send_attempt", "override")
    op.drop_column("linkedin_send_queue", "send_now_by")
    op.drop_column("linkedin_send_queue", "send_now")
    op.drop_column("outreach_draft", "send_now_by")
    op.drop_column("outreach_draft", "send_now_at")
