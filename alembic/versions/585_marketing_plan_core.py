"""The Marketing Control panel's plan tables (CP1a): motions, channels and results tiles.

Revision ID: 585
Revises: 584
Create Date: 2026-11-16

Schema only, nothing seeded: an admin loads the plan (gtm/tools/control_panel_seed.py). Nothing is backfilled and no existing table changes.
The number is a placeholder until Build renumbers it onto its train. Idempotent and reversible.
"""
from alembic import op

revision = "585"
down_revision = "584"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TABLE IF NOT EXISTS mp_motion ("
               "id UUID PRIMARY KEY, key VARCHAR(40) NOT NULL UNIQUE, letter VARCHAR(2), name VARCHAR(120) NOT NULL, purpose TEXT, goal TEXT,"
               " lead_user_ids JSONB NOT NULL DEFAULT '[]', lead_note VARCHAR(200), verdict VARCHAR(20), verdict_reason TEXT,"
               " verdict_set_by_id UUID REFERENCES users(id) ON DELETE SET NULL, verdict_set_at TIMESTAMP, sort_order INTEGER NOT NULL DEFAULT 0,"
               " program_value VARCHAR(120), created_at TIMESTAMP NOT NULL DEFAULT now())")
    op.execute("CREATE TABLE IF NOT EXISTS mp_channel ("
               "id UUID PRIMARY KEY, motion_id UUID NOT NULL REFERENCES mp_motion(id) ON DELETE CASCADE, name VARCHAR(200) NOT NULL,"
               " owner_user_id UUID REFERENCES users(id) ON DELETE SET NULL, owner_note VARCHAR(200), rhythm VARCHAR(200), works_in VARCHAR(30),"
               " approver_user_id UUID REFERENCES users(id) ON DELETE SET NULL, approver_note VARCHAR(200), tool VARCHAR(200), measured_by VARCHAR(300),"
               " state VARCHAR(20) NOT NULL DEFAULT 'planned', state_reason VARCHAR(300), result_so_far TEXT, result_source VARCHAR(200), result_as_of TIMESTAMP,"
               " linked_event_id UUID, sort_order INTEGER NOT NULL DEFAULT 0, import_key VARCHAR(64) UNIQUE, created_at TIMESTAMP NOT NULL DEFAULT now())")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_channel_motion_id ON mp_channel (motion_id)")
    op.execute("CREATE TABLE IF NOT EXISTS mp_tile ("
               "id UUID PRIMARY KEY, motion_id UUID NOT NULL REFERENCES mp_motion(id) ON DELETE CASCADE, label VARCHAR(200) NOT NULL,"
               " source_kind VARCHAR(20) NOT NULL DEFAULT 'manual', source_ref VARCHAR(200), target NUMERIC, context VARCHAR(200), window_days INTEGER,"
               " value NUMERIC, value_source VARCHAR(200), value_as_of TIMESTAMP, sort_order INTEGER NOT NULL DEFAULT 0)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_tile_motion_id ON mp_tile (motion_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS mp_tile")
    op.execute("DROP TABLE IF EXISTS mp_channel")
    op.execute("DROP TABLE IF EXISTS mp_motion")
