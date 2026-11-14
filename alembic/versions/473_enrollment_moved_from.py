"""Take out or move several people at once on a sequence's People tab (14 Nov).

Revision ID: 473
Revises: 472
Create Date: 2026-11-14

Rakesh, 14 Nov (R5): on the People tab select several people; Take out, or Move to another sequence; moved people start the new sequence at
step 1; the old enrolment counts as taken out, never finished. One new empty column (where an enrolment was moved from) and a What's new row.
No existing row is rewritten.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "473"
down_revision = "472"
branch_labels = None
depends_on = None

VERSION = "v5.12-bulk-move"
_REP = (
    "On a sequence's People tab you can now tick several people, or everyone who matches your filters, and take them out or move them to another sequence "
    "in one go. Someone moved is taken out of this sequence (never counted as finished) and starts the other one at step 1, with the same rep sending. "
    "Before you confirm a move you see who will move and who stays, with the reason. A cool-down or a teammate's recent touch does not hold a move, because "
    "you are already working them; do not contact, an opt-out and the other blockers still do. In a campaign where emails are reviewed, moved people wait for room "
    "in the rep's day like anyone new."
)
_ADMIN = _REP + " As an admin you can do this for any rep's people; each bulk action is in the access log."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-bulk-move-people": ["ae", "sdr", "partner"], "admin-bulk-move-people": ["admin"]}


def upgrade() -> None:
    op.add_column("enrollments", sa.Column("moved_from_enrollment_id", UUID(as_uuid=True), sa.ForeignKey("enrollments.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_enrollments_moved_from", "enrollments", ["moved_from_enrollment_id"], postgresql_where=sa.text("moved_from_enrollment_id IS NOT NULL"))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Take out or move several people at once", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_enrollments_moved_from", table_name="enrollments")
    op.drop_column("enrollments", "moved_from_enrollment_id")
