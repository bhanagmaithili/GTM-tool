"""What's new: the Checker re-runs after an edit, and every check is listed with its plain name (18 Nov).

Revision ID: 895
Revises: 882
Create Date: 2026-11-18

No schema change: a What's new row only. The number and the down revision are placeholders until Build renumbers this onto its train (it chains from 882, the head on the tip this was cut from). Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "895"
down_revision = "882"
branch_labels = None
depends_on = None

VERSION = "v5.99-recheck"
_BASE = (
    "The Checker panel in Review & send now says 'Edited since the last check' as soon as you save a change to a draft the agent wrote. When you press Send for review on a draft you edited, the Checker runs again once, automatically, and its new verdict appears in the panel "
    "and in History ('Re-checked before review'); the send is never held up by it. You can also press Re-check in the panel at any time: it asks first, because each run is a paid Checker run, and History says 'Re-checked after an edit'. "
    "If the Checker is switched off or does not answer within ten minutes, the panel says so in plain words ('The check did not answer, try again') and you can press Re-check again. The panel also lists every check, passes included: each row has the check's id and plain name and what it verifies "
    "(C1 Facts, C2 Client naming, C3 Placeholders, C4 Brand and style, C5 Claims rules, C6 Positioning, C7 SEO and links, C8 Duplicates, C9 Format limits, C10 Safety, and C11 Guidelines when house style or writing guidelines are sent). Passed checks are folded behind '<N> checks passed' and show when you open them. Checks only advise; nothing is sent or posted."
)
_NOTES = {
    "marketing": _BASE,
    "marketing_head": _BASE + " When you review a draft you see the same panel, so you can tell at a glance whether the verdict is about the text you are reading.",
    "admin": _BASE + " Nothing new to switch on: the re-run rides the existing Marketing content pipeline slot, so when that Studio slot is off, nothing is re-checked and the panel says so.",
}
_SIMULATIONS = {"marketing-recheck": ["marketing", "marketing_head", "admin"], "marketing-checks-listed": ["marketing", "marketing_head", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Re-check, checks', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
