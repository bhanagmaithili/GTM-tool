"""Keep what a meeting's notes say about who joined, and let the job say why it marked a meeting.

Revision ID: 224
Revises: 223
Create Date: 2026-11-02

Each note is read once, so its answer stays on the note. A meeting can now be marked held from its notes, or a no-show
because only our people spoke on the recording. Meetings from before this migration keep what they had, so nothing changes
on them when this ships: meetings_judged_from takes the time it runs, and a tool goes back over older ones on request.
"""
import sqlalchemy as sa
from alembic import op

revision = "224"
down_revision = "223"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workspace_settings", sa.Column("meetings_judged_from", sa.DateTime(), server_default=sa.text("(now() AT TIME ZONE 'utc')"), nullable=True))
    op.add_column("meeting_notes", sa.Column("client_joined", sa.String(length=8), nullable=True))
    op.add_column("meeting_notes", sa.Column("client_joined_why", sa.Text(), nullable=True))
    op.drop_constraint("ck_meetings_outcome_source", "meetings", type_="check")
    op.create_check_constraint("ck_meetings_outcome_source", "meetings", "outcome_source IN ('manual', 'recording', 'stage_move', 'email', 'notes', 'no_client')")


def downgrade() -> None:
    op.drop_column("workspace_settings", "meetings_judged_from")
    op.execute("UPDATE meetings SET outcome_source = NULL WHERE outcome_source IN ('notes', 'no_client')")
    op.drop_constraint("ck_meetings_outcome_source", "meetings", type_="check")
    op.create_check_constraint("ck_meetings_outcome_source", "meetings", "outcome_source IN ('manual', 'recording', 'stage_move', 'email')")
    op.drop_column("meeting_notes", "client_joined_why")
    op.drop_column("meeting_notes", "client_joined")
