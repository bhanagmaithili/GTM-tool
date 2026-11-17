"""D43-3: a fireside's Framer-form sign-ups are kept against the event (event_signups, website_forms.event_id).

Revision ID: 853
Revises: 852
Create Date: 2026-11-18

A nullable column on website_forms and a new table; nothing is backfilled and nothing is sent. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""
from alembic import op

revision = "853"
down_revision = "852"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE website_forms ADD COLUMN IF NOT EXISTS event_id uuid REFERENCES events(id) ON DELETE SET NULL")
    op.execute(
        "CREATE TABLE IF NOT EXISTS event_signups ("
        "id uuid PRIMARY KEY, event_id uuid NOT NULL REFERENCES events(id) ON DELETE CASCADE, lead_id uuid, form_key varchar(80), name varchar(200), email varchar(320), "
        "company varchar(200), title varchar(200), note text, created_at timestamp NOT NULL DEFAULT now())"
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_event_signups_email ON event_signups (event_id, lower(email)) WHERE email IS NOT NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_event_signups_event ON event_signups (event_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS event_signups")
    op.execute("ALTER TABLE website_forms DROP COLUMN IF EXISTS event_id")
