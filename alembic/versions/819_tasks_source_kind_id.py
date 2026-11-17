"""Tasks: which item a task is about (source_kind, source_id), backfilled from system_key (X-11, Marketing My day).

Revision ID: 819
Revises: 818
Create Date: 2026-11-17

Placeholder number until Build renumbers it onto its train. Two nullable columns and a backfill; nothing is deleted, dismissed or changed besides these two columns.
NO unique index yet. Only after a Rakesh-approved dry run of the duplicate open rows (kept: the oldest, the rest dismissed), the index would be:

    CREATE UNIQUE INDEX uq_tasks_open_source ON tasks (source_kind, source_id)
    WHERE source_kind IS NOT NULL AND status IN ('open', 'needs_approval');

Backfill by system_key prefix (source_id is what follows the prefix, so a Run/step or Piece/step pair stays unique):
event_item: -> event_item, event_logistics: -> event_logistics, content_run: -> content_step, content_measure: -> measure,
content_staged: -> staged_page (source_id = the piece), source audit_finding -> audit_finding (the finding id), source marketing_signal -> lead.
The read model (gtm.modules.myday.marketing) resolves content_step rows to their piece at read time.
"""

import sqlalchemy as sa
from alembic import op

revision = "819"
down_revision = "818"
branch_labels = None
depends_on = None

_PREFIXES = (("event_item:", "event_item"), ("event_logistics:", "event_logistics"), ("content_run:", "content_step"), ("content_measure:", "measure"))


def upgrade() -> None:
    op.add_column("tasks", sa.Column("source_kind", sa.String(32), nullable=True))
    op.add_column("tasks", sa.Column("source_id", sa.String(200), nullable=True))
    for prefix, kind in _PREFIXES:
        op.execute(sa.text(
            f"UPDATE tasks SET source_kind = '{kind}', source_id = substr(system_key, {len(prefix) + 1}) "
            f"WHERE source_kind IS NULL AND system_key LIKE '{prefix}%'"))
    op.execute(sa.text(
        "UPDATE tasks SET source_kind = 'staged_page', source_id = split_part(system_key, ':', 2) "
        "WHERE source_kind IS NULL AND system_key LIKE 'content_staged:%'"))
    op.execute(sa.text(
        "UPDATE tasks SET source_kind = 'audit_finding', source_id = action_payload ->> 'finding_id' "
        "WHERE source_kind IS NULL AND source = 'audit_finding' AND action_payload ->> 'finding_id' IS NOT NULL"))
    op.execute(sa.text(
        "UPDATE tasks SET source_kind = 'lead', source_id = system_key "
        "WHERE source_kind IS NULL AND source = 'marketing_signal' AND system_key IS NOT NULL"))


def downgrade() -> None:
    op.drop_column("tasks", "source_id")
    op.drop_column("tasks", "source_kind")
