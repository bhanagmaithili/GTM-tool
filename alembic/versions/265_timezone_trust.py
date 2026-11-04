"""Time zone trust (spec 53.6): where each prospect's time zone came from, and What's new for it.

Revision ID: 265
Revises: 269
Create Date: 2026-11-04

``contacts.timezone_source``: verified (a rep set it, or enrichment found it with a city), inferred (from where they are,
their phone or their company's HQ) or fallback (only a default). Nullable, and nothing is backfilled: older values are
read by the same rule each time (prospects/zone_trust.py). The repair tool (gtm/tools/repair_timezones.py) is a dry run
unless Rakesh says --apply.

Revises 268 for now; whoever merges re-points ``down_revision`` at main's single head, so the chain keeps one head.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "265"
down_revision = "269"
branch_labels = None
depends_on = None

VERSION = "v4.28-tz"
_REPS = (
    "Each prospect's local time now says how sure it is: Verified (you or enrichment set it), Inferred (from their location, "
    "phone or company HQ). When all we have is a default guess it says Time zone unknown instead of a clock, and it's never "
    "shown as in or after their hours. Unknown never stops a call: they stay in Start calling, Call & next and My day, after "
    "the people known to be in their hours. Set a time zone on the prospect and it becomes Verified. Prospects has a Time zone "
    "unknown filter with a count."
)
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS,
    "admin": (
        "Prospect time zones carry a source: verified, inferred or fallback (a default guess, shown as Time zone unknown). "
        "Calling hours use verified and inferred only, and an unknown zone never blocks a call. A repair run that fills unknown "
        "and fallback zones (active campaign contacts first) is ready as a dry run; it changes nothing until Rakesh approves it."
    ),
}
_SIMULATIONS = {"rep-time-zone-labels": ["ae", "sdr"]}


def upgrade() -> None:
    op.add_column("contacts", sa.Column("timezone_source", sa.String(12)))
    op.create_check_constraint("ck_contacts_timezone_source", "contacts", "timezone_source IS NULL OR timezone_source IN ('verified', 'inferred', 'fallback')")
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Time zones you can trust', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_constraint("ck_contacts_timezone_source", "contacts", type_="check")
    op.drop_column("contacts", "timezone_source")
