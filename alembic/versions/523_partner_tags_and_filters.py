"""Rep tags belong to a workspace, and What's new for Partnerships' tags and account filters (14 Nov, partnerships end-to-end, group D).

Revision ID: 523
Revises: 508
Create Date: 2026-11-14

rep_tags.workspace: 'sales' for every tag that exists, so Sales sees exactly what it saw. A tag made while working in Partnerships is a
partner tag and is offered only there. Number and parent are placeholders: Deploy renumbers in landing order (parent 516 once the A-C groups land).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "523"
down_revision = "508"
branch_labels = None
depends_on = None

VERSION = "v5.23-ptr-tags"
_NOTE = (
    "Partnerships accounts now take your tags and more filters. On Accounts, tick accounts and use Tag to put one of your tags on them, or open an account and add a tag in its Tags card. "
    "A Tag filter, an Industry filter and a Designation filter sit beside the partner type, platform and tier filters. Industry and Designation are a text box each: type words such as software or vice president "
    "and press Enter (VP and SVP count as vice president; Designation finds accounts with someone whose title has those words). Your Partnerships tags are separate from your Sales tags: a tag made here is only offered here, "
    "and a shared one is shared with the partnerships team. Find a partner also takes a pasted list of company names, one per line or with commas: each name is matched exactly (name or domain, ignoring case and endings like Inc.), shows as a chip, and a name no partner account has is flagged not found. Turn off Match names exactly to search for the words anywhere."
)
_SIMULATIONS = {"partner-tags-and-filters": ["partner"]}


def upgrade() -> None:
    op.add_column("rep_tags", sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"))
    # A rep may use the same tag name in each workspace.
    op.drop_index("ux_rep_tags_owner_name", table_name="rep_tags")
    op.create_index("ux_rep_tags_owner_name", "rep_tags", ["owner_id", "workspace", sa.text("lower(name)")], unique=True)
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partnerships: tags, Industry and Designation filters, pasted lists', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps({"partner": _NOTE}), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ux_rep_tags_owner_name", table_name="rep_tags")
    op.execute("DELETE FROM rep_tags WHERE workspace <> 'sales'")
    op.create_index("ux_rep_tags_owner_name", "rep_tags", ["owner_id", sa.text("lower(name)")], unique=True)
    op.drop_column("rep_tags", "workspace")
