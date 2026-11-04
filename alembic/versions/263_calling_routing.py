"""Settings > Calling: the tools, the Aircall connection, each rep's Aircall user and number, the country rules, and Aircall dials (spec 54).

Revision ID: 263
Revises: 257
Create Date: 2026-11-04

Starts with Rakesh's rules: the US and India by Phone, everywhere else by Aircall, and reps may choose. No credentials are
written here: an admin enters them in Settings > Calling, and the AIRCALL_* environment values are the fallback until then.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "263"
down_revision = "257"
branch_labels = None
depends_on = None

VERSION = "v4.29-calling"
_REPS = (
    "The Call button now picks the tool by the number's country and says which: Call · Phone for the US and India, as today, and "
    "Call · Aircall for everywhere else, which rings your Aircall app and dials from your own Aircall number. The small menu beside it "
    "calls once with the other tool, and you can keep your own choice for a country. If Aircall can't dial for you, the call goes by "
    "Phone and says why. When we can't tell the country, you pick. Aircall's recording and summary land on the same call log."
)
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS,
    "admin": (
        "Settings > Calling: the tools, the Aircall connection (entered there only, kept sealed, with a test button), each rep's Aircall "
        "user and number, and the country rules, first match wins: US and India by Phone, everything else by Aircall. A switch lets reps "
        "choose a different tool. Until Aircall is connected there, the old environment credentials are used."
    ),
}
_SIMULATIONS = {"rep-call-routing": ["ae", "sdr"]}


def upgrade() -> None:
    op.create_table(
        "calling_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tools_on", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("rules", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("default_tool", sa.String(16), nullable=False),
        sa.Column("override_allowed", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("aircall_sealed", sa.Text(), nullable=True),
        sa.Column("aircall_connected_at", sa.DateTime(), nullable=True),
        sa.Column("updated_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("id = 1", name="ck_calling_settings_one_row"),
    )
    op.create_table(
        "calling_reps",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("aircall_user_id", sa.Integer(), nullable=True),
        sa.Column("aircall_user_email", sa.String(320), nullable=True),
        sa.Column("aircall_number_id", sa.Integer(), nullable=True),
        sa.Column("aircall_number", sa.String(40), nullable=True),
        sa.Column("preferences", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "calling_dials",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("digits", sa.String(40), nullable=False),
        sa.Column("aircall_user_id", sa.Integer(), nullable=True),
        sa.Column("aircall_call_id", sa.String(40), nullable=True),
        sa.Column("activity_id", UUID(as_uuid=True), sa.ForeignKey("activities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_calling_dials_match", "calling_dials", ["digits", "started_at"])
    op.create_index("ix_calling_dials_call", "calling_dials", ["aircall_call_id"])
    bind = op.get_bind()
    bind.execute(
        sa.text("INSERT INTO calling_settings (id, tools_on, rules, default_tool, override_allowed) VALUES (1, CAST(:tools AS jsonb), CAST(:rules AS jsonb), 'aircall', true)"),
        {"tools": json.dumps({"phone": True, "aircall": True}), "rules": json.dumps([{"countries": ["US"], "tool": "phone"}, {"countries": ["IN"], "tool": "phone"}])},
    )
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Calls go by Phone or Aircall by country', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) "
            "ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_calling_dials_call", table_name="calling_dials")
    op.drop_index("ix_calling_dials_match", table_name="calling_dials")
    op.drop_table("calling_dials")
    op.drop_table("calling_reps")
    op.drop_table("calling_settings")
