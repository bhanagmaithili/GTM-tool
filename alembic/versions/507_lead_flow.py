"""Lead flow (R21 release 4, 14 Nov 2026): the Marketing leads chat space (off, no webhook) and a What's new row.

Revision ID: 507
Revises: 506
Create Date: 2026-11-14

Nothing posts until an admin pastes the space's webhook, enables it, and switches the chat post on. No lead or account is touched.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "507"
down_revision = "506"
branch_labels = None
depends_on = None

VERSION = "v5.22-lead-flow"
_NOTES = {"admin": 'Leads the automation accepts now go on: the company is added to Sales sourcing tagged marketing (Annie reviews it there, and approving and assigning it in the Account Backlog turns the lead into Converted), and a chat post can announce the SDR once the Marketing leads chat space is set up in Settings. Both stay off until an admin switches on lead automation; nothing changes for leads today.', "annie": 'Leads the automation accepts now go on: the company is added to Sales sourcing tagged marketing (Annie reviews it there, and approving and assigning it in the Account Backlog turns the lead into Converted), and a chat post can announce the SDR once the Marketing leads chat space is set up in Settings. Both stay off until an admin switches on lead automation; nothing changes for leads today.'}
_SIMULATIONS = {"admin-lead-flow": ["admin", "annie"]}


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text(
        "INSERT INTO notification_chat_spaces (id, key, name, webhook_sealed, enabled) "
        "SELECT :id, 'marketing_leads', 'Marketing leads', NULL, false WHERE NOT EXISTS (SELECT 1 FROM notification_chat_spaces WHERE key = 'marketing_leads')"
    ), {"id": uuid.uuid4()})
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Marketing leads flow on', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM notification_chat_spaces WHERE key = 'marketing_leads' AND webhook_sealed IS NULL"))
