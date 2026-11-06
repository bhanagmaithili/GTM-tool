"""FAQs: approved FAQs, the suggestions waiting for an admin, and the What's new (6 Nov).

Revision ID: 357
Revises: 354
Create Date: 2026-11-06

Adds faq and faq_suggestion. A suggestion's source is the client's reply it came from (ON DELETE CASCADE, so a deleted prospect takes its suggestions with it). No existing table changes.
Provisional number: Deploy assigns the real one.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "357"
down_revision = "354"
branch_labels = None
depends_on = None

VERSION = "v4.62-faqs"
_REP = "Settings → FAQs holds the team's approved answers to questions clients ask. When the CRM writes a reply or a message, it is given the few FAQs that match, so the answer is the one the team agreed. The draft shows which FAQ it used, and says when no FAQ covers a factual question so you can send that question to Suggestions. You still read every draft before it goes."
_ADMIN = _REP + " Admins add and edit FAQs on the first tab, tag each one by product area, motion and persona, and say whether it is for Sales, Partnerships or both. The second tab, Suggestions, shows questions clients asked more than once in replies, with how a rep answered, cleaned of names, emails, phone numbers and links. Accept it as it is, edit it first, merge it into an FAQ you already have, or reject it for good. An answer that mentions a price, discount, legal term, security claim or commitment is marked and needs a second look before it can be accepted."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-faqs": ["ae", "sdr"], "admin-faqs": ["admin"]}


def upgrade() -> None:
    op.create_table(
        "faq",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("question", sa.String(300), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("topic", sa.String(60), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="approved"),
        sa.Column("workspace", sa.String(12), nullable=False, server_default="sales"),
        sa.Column("product_area", sa.String(60), nullable=True),
        sa.Column("motion", sa.String(60), nullable=True),
        sa.Column("persona", sa.String(60), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("use_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "faq_suggestion",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("question", sa.String(300), nullable=False),
        sa.Column("rep_answer", sa.Text(), nullable=True),
        sa.Column("answers", postgresql.JSONB(), nullable=True),
        sa.Column("review_for", postgresql.JSONB(), nullable=True),
        sa.Column("workspace", sa.String(12), nullable=False, server_default="sales"),
        sa.Column("question_key", sa.String(120), nullable=False),
        sa.Column("source_activity_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("activities.id", ondelete="CASCADE"), nullable=True),
        sa.Column("asked_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
    )
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'FAQs', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_table("faq_suggestion")
    op.drop_table("faq")
