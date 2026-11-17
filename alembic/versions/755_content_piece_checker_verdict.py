"""A content piece keeps what the pipeline's Checker said about its draft, and What's new tells Marketing.

Revision ID: 755
Revises: 754
Create Date: 2026-11-17

Adds check_verdict, check_issues, check_at and check_raw to content_pieces (all nullable, nothing backfilled) and one What's new row. The number is a placeholder until Build renumbers it onto its train.
Idempotent: columns are added only if missing; the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "755"
down_revision = "754"
branch_labels = None
depends_on = None

VERSION = "v5.58-mktcheck"
_NOTES = {
    "marketing": "In Review and send, a piece the content pipeline drafted now shows what its Checker said: pass, flag or fail, with each issue and the text it points at. A fail shows in red above Approve. It only shows what the Checker found: you still decide whether to approve. Nothing is sent.",
}
_SIMULATIONS = {"marketing-checker-panel": ["marketing"]}


def upgrade() -> None:
    bind = op.get_bind()
    existing = {c["name"] for c in sa.inspect(bind).get_columns("content_pieces")}
    for name, kind in (("check_verdict", sa.String(8)), ("check_issues", postgresql.JSONB()), ("check_at", sa.DateTime()), ("check_raw", postgresql.JSONB())):
        if name not in existing:
            op.add_column("content_pieces", sa.Column(name, kind, nullable=True))
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Checker panel', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    for name in ("check_raw", "check_at", "check_issues", "check_verdict"):
        op.drop_column("content_pieces", name)
