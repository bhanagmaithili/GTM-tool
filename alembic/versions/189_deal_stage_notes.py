"""The note a rep leaves when a deal moves into a stage that needs one, and whether to keep watching the deal for intent.

``deal_stage_note`` keeps every note. A spoken note's recording sits in ``sourcing_comment_audio``, and its words arrive
when it's been transcribed. ``deals`` gains ``keep_watching`` and ``watch_until``. The stages that need a note are a flag
in the stage rules, so a workspace that has saved its own rules gets the flag on the default stages here.

Revision ID: 189
Revises: 188
Create Date: 2026-10-30
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "189"
down_revision = "188"
branch_labels = None
depends_on = None

DEFAULT_STAGES = ("closed_lost", "not_a_fit", "cold", "on_hold", "nurture", "reprospect", "churned", "closed_won")
FLAG = "needs_note"


def _uuid(name: str, *args, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), *args, **kwargs)


def _saved_rules(connection) -> list | None:
    row = connection.execute(sa.text("SELECT options FROM picklists WHERE entity = 'deal' AND field = 'stage_rules'")).first()
    if row is None:
        return None
    return row[0] if isinstance(row[0], list) else json.loads(row[0])


def _save_rules(connection, rules: list) -> None:
    connection.execute(sa.text("UPDATE picklists SET options = CAST(:options AS jsonb) WHERE entity = 'deal' AND field = 'stage_rules'"), {"options": json.dumps(rules)})


def with_note_flags(rules: list) -> list:
    """A workspace's saved stage rules, with the flag on each default stage. A stage it never saved a rule for gets a row."""
    updated = [{**option, "flags": {**(option.get("flags") or {}), FLAG: True}} if option.get("value") in DEFAULT_STAGES else option for option in rules]
    seen = {option.get("value") for option in updated}
    return updated + [{"value": stage, "label": stage.replace("_", " ").title(), "flags": {FLAG: True}} for stage in DEFAULT_STAGES if stage not in seen]


def upgrade() -> None:
    op.add_column("deals", sa.Column("keep_watching", sa.String(8), nullable=False, server_default="yes"))
    op.add_column("deals", sa.Column("watch_until", sa.Date(), nullable=True))
    op.create_check_constraint("ck_deals_keep_watching", "deals", "keep_watching IN ('yes', 'no', 'until')")

    op.create_table(
        "deal_stage_note",
        _uuid("id", primary_key=True),
        _uuid("deal_id", sa.ForeignKey("deals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_stage", sa.String(), nullable=True),
        sa.Column("to_stage", sa.String(), nullable=False),
        _uuid("author_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        # Empty until a spoken note has been written out.
        sa.Column("note", sa.Text(), nullable=True),
        _uuid("audio_id", sa.ForeignKey("sourcing_comment_audio.id", ondelete="SET NULL"), nullable=True),
        sa.Column("transcript_status", sa.String(8), nullable=True),
        sa.Column("transcript_error", sa.Text(), nullable=True),
        sa.Column("reason_category", sa.String(), nullable=False),
        sa.Column("competitor", sa.String(), nullable=True),
        sa.Column("keep_watching", sa.String(8), nullable=False),
        sa.Column("watch_until", sa.Date(), nullable=True),
        sa.Column("reengage_trigger", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("keep_watching IN ('yes', 'no', 'until')", name="ck_deal_stage_note_keep_watching"),
    )
    op.create_index("ix_deal_stage_note_deal", "deal_stage_note", ["deal_id", "created_at"])
    op.create_index("ix_deal_stage_note_audio", "deal_stage_note", ["audio_id"], postgresql_where=sa.text("audio_id IS NOT NULL"))

    connection = op.get_bind()
    rules = _saved_rules(connection)
    if rules is not None:
        _save_rules(connection, with_note_flags(rules))


def downgrade() -> None:
    connection = op.get_bind()
    rules = _saved_rules(connection)
    if rules is not None:
        for option in rules:
            (option.get("flags") or {}).pop(FLAG, None)
        _save_rules(connection, rules)
    op.drop_table("deal_stage_note")
    op.drop_constraint("ck_deals_keep_watching", "deals", type_="check")
    op.drop_column("deals", "watch_until")
    op.drop_column("deals", "keep_watching")
