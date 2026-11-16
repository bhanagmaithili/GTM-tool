"""What's new: an account with a deal on hold gets no campaign outreach (Rakesh, 16 Nov).

Revision ID: 571
Revises: 570
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. Nothing is applied to campaigns or drafts that already exist; the rule is read when someone is
added and when a step comes due. The number is a placeholder: Build re-parents it onto its train (down_revision is main's head when this was written).
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "571"
down_revision = "570"
branch_labels = None
depends_on = None

VERSION = "v5.36-onholdacct"
_REP = "While an account has a deal that is On hold, nobody at that account gets campaign outreach. You cannot add any of its people to a campaign, however you add them: one by one, with Start campaign, from an event or with everyone at the account. You see 'This account has an on-hold deal: outreach paused until it moves out of on hold.' and there is no override, even for the deal's owner. If someone at the account is already in one of your campaigns, each step that comes due waits in Needs you with that note and does not go. The campaign is not ended for you. When the deal moves out of On hold, the held steps come back to Review by themselves, for you to approve again. Deals in Nurture, Backlog or Cold do not pause an account, and nothing changes for open deals."
_ADMIN = "An account with a deal On hold is now paused for outreach: none of its people can be added to any campaign, by anyone, admins included, and by any route: by hand, Start campaign, events, lead automation and the Monday drafts. There is no override. For campaigns already running, steps that come due for people at the account are held in Needs you with the note; no campaign is ended and no existing draft was changed by this release. When the deal moves out of On hold the held steps return to the rep's Review to approve again, with nobody pressing anything. Nurture, Backlog and Cold deals do not pause an account. The rules for open deals, including the owner's and the discovery ones, are unchanged."
_PARTNER = "In Partnerships too, while an account has a deal On hold, in either Sales or Partnerships, nobody at that account gets campaign outreach. You cannot add its people to a sequence and there is no override. If one is already in a campaign, each step that comes due waits in Needs you with the note and does not go; the campaign is not ended, and the steps come back to Review to approve again when the deal moves out of On hold."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "partner": _PARTNER}
_SIMULATIONS = {"rep-on-hold-account-paused": ["ae", "sdr"], "admin-on-hold-account-paused": ["admin"], "partner-on-hold-account-paused": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'No outreach while a deal is on hold', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
