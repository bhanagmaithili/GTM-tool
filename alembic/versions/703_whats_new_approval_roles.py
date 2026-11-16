"""What's new: approval steps can go to a role (Ask 12 roles follow-up).

Revision ID: 703
Revises: 702
Create Date: 2026-11-16

No schema change: updates the notes of the "Approval steps" What's new row (v5.45-mktchains) to say a step can be a role, and adds a role simulation line. Safe to run when the row is
absent (it updates nothing). The number is a placeholder until Build renumbers it onto its train.
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "703"
down_revision = "702"
branch_labels = None
depends_on = None

VERSION = "v5.45-mktchains"
_NOTES = {
    "marketing": "A kind of piece can now have more than one approval step, for example a product check before the final approver, or the account owner first. In Review & send the piece shows which step it is on and who it is waiting for. Analyst and PR briefings are a new kind of piece. Kinds with no steps set work as before.",
    "admin": "Review & send > Approval settings now has Approval steps for each kind of piece: add up to five steps, each a person or a role (the account owner, the piece's author, the product reviewer, the client step or the named answerer). Name who holds the product, client and named-answerer roles in the same place. An optional step is skipped when nobody holds its role. Nothing changes for a kind until you add steps.",
}


def upgrade() -> None:
    op.get_bind().execute(sa.text("UPDATE release SET notes_by_persona = CAST(:notes AS jsonb) WHERE version = :version"), {"notes": json.dumps(_NOTES), "version": VERSION})


def downgrade() -> None:
    pass
