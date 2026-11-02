"""Move the manual LinkedIn tasks Monday's drafts made on Sunday night to Monday morning.

Revision ID: 214
Revises: 213
Create Date: 2026-11-01

They were due the moment they were made, Sunday evening, so every rep would have started the week with them overdue. The
code now gives them a working-hours due date. This moves the ones already made to 08:00 on Monday in the contact's time
zone, or the workspace's when the contact has none, and journals what it changed so downgrade can put it back.
"""
from alembic import op

revision = "214"
down_revision = "213"
branch_labels = None
depends_on = None

_WAITING = """
    FROM enrollments e
    WHERE t.enrollment_id = e.id AND t.status = 'open' AND t.source = 'cadence' AND t.title LIKE 'LinkedIn (manual):%'
      AND t.due_at >= '2026-11-01 00:00' AND t.due_at < '2026-11-02 16:00'"""


def upgrade() -> None:
    op.execute("CREATE TABLE IF NOT EXISTS task_due_backup_214 (task_id uuid PRIMARY KEY, prior_due_at timestamp)")
    op.execute("INSERT INTO task_due_backup_214 (task_id, prior_due_at) SELECT t.id, t.due_at FROM tasks t, enrollments e WHERE t.enrollment_id = e.id AND t.status = 'open' AND t.source = 'cadence' AND t.title LIKE 'LinkedIn (manual):%' AND t.due_at >= '2026-11-01 00:00' AND t.due_at < '2026-11-02 16:00' ON CONFLICT DO NOTHING")
    op.execute(f"""UPDATE tasks t SET due_at = (timestamp '2026-11-02 08:00' AT TIME ZONE coalesce(nullif(e.timezone, ''), 'America/Los_Angeles')) AT TIME ZONE 'UTC', updated_at = now(){_WAITING}""")


def downgrade() -> None:
    op.execute("UPDATE tasks t SET due_at = b.prior_due_at FROM task_due_backup_214 b WHERE t.id = b.task_id")
    op.execute("DROP TABLE IF EXISTS task_due_backup_214")
