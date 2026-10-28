"""Inbox items of alert types nothing sends any more move to Done, so they stop sitting in "Needs action" and "Updates".

The types are the classic home page's insight cards and events that are activity types, not alerts (see RETIRED in
gtm/modules/inbox/kinds.py; the list here is frozen as it was). Every row stays, unread ones are marked read, and Done
shows them under this migration's date, which the downgrade uses to open them again.

Revision ID: 171
Revises: 170
Create Date: 2026-10-28
"""
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "171"
down_revision = "170"
branch_labels = None
depends_on = None

RETIRED = (
    "deal_no_next_step", "no_next_steps", "missing_close_date", "qualified_lead", "at_risk", "stale_deal", "cooling_sequence", "no_pre_brief",
    "research_blocker", "hot_prospect", "email_opened", "email_link_clicked", "demo_scheduled", "demo_done", "demo_rescheduled",
)
DONE_AT = datetime(2026, 10, 28)
PARAMS = {"at": DONE_AT, "kinds": list(RETIRED)}
CLOSE = sa.text(
    "UPDATE notifications SET dismissed_at = :at, read_at = COALESCE(read_at, :at) "
    "WHERE type = ANY(:kinds) AND dismissed_at IS NULL AND accepted_at IS NULL"
)
REOPEN = sa.text("UPDATE notifications SET dismissed_at = NULL WHERE type = ANY(:kinds) AND dismissed_at = :at")


def upgrade() -> None:
    op.get_bind().execute(CLOSE, PARAMS)


def downgrade() -> None:
    op.get_bind().execute(REOPEN, PARAMS)
