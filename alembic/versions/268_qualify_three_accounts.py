"""Rakesh, 4 Nov 2026: Hardis Supply Chain, Kofile and Skymetrix GmbH are qualified, and Skymetrix and its two waiting
prospects go to Bhavya ("they're all qualified, assign the unassigned as well to bhavya").

These three were the only accounts with waiting prospects that spec 51 would have held back for an ICP check (flagged by
the old prospect CSV upload, with no sourcing verdict, deal, meeting or win). It ships in the same deploy as 253, so their
12 prospects never leave the queues. Each change applies only if the row is still as it was, so nobody's later edit is
overwritten.

Revision ID: 268
Revises: 253
Create Date: 2026-11-04
"""
import sqlalchemy as sa
from alembic import op

revision = "268"
down_revision = "253"
branch_labels = None
depends_on = None

ACCOUNTS = ("3325cc32-ad19-481c-9d86-49b84e44c386", "a853580d-7041-4cd5-a503-08777fb0fb9d", "8474b3e8-c5db-42fb-9a28-6eb858c96ecc")
SKYMETRIX = "8474b3e8-c5db-42fb-9a28-6eb858c96ecc"
PROSPECTS = ("f014b939-0400-4ae5-a470-ad8bfc385a81", "0f2abcea-fd20-48cc-b5be-4309839ef8b4")
BHAVYA = "b0f0c4de-a44d-48b0-9044-65cc769ebf2d"
REASON = "Qualified by Rakesh, 4 Nov 2026"


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text("UPDATE companies SET icp_verdict = 'Target', icp_check = 'done', icp_checked_at = now(), icp_reason = :reason WHERE id = ANY(CAST(:ids AS uuid[])) AND icp_verdict IS NULL"),
        {"reason": REASON, "ids": list(ACCOUNTS)},
    )
    conn.execute(sa.text("UPDATE companies SET assigned_to_id = CAST(:bhavya AS uuid) WHERE id = CAST(:id AS uuid) AND assigned_to_id IS NULL AND EXISTS (SELECT 1 FROM users WHERE id = CAST(:bhavya AS uuid))"), {"bhavya": BHAVYA, "id": SKYMETRIX})
    conn.execute(
        sa.text("UPDATE contacts SET assigned_to_id = CAST(:bhavya AS uuid) WHERE id = ANY(CAST(:ids AS uuid[])) AND assigned_to_id IS NULL AND EXISTS (SELECT 1 FROM users WHERE id = CAST(:bhavya AS uuid))"),
        {"bhavya": BHAVYA, "ids": list(PROSPECTS)},
    )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE contacts SET assigned_to_id = NULL WHERE id = ANY(CAST(:ids AS uuid[])) AND assigned_to_id = CAST(:bhavya AS uuid)"), {"bhavya": BHAVYA, "ids": list(PROSPECTS)})
    conn.execute(sa.text("UPDATE companies SET assigned_to_id = NULL WHERE id = CAST(:id AS uuid) AND assigned_to_id = CAST(:bhavya AS uuid)"), {"bhavya": BHAVYA, "id": SKYMETRIX})
    conn.execute(
        sa.text("UPDATE companies SET icp_verdict = NULL, icp_check = NULL, icp_checked_at = NULL, icp_reason = NULL WHERE id = ANY(CAST(:ids AS uuid[])) AND icp_reason = :reason"),
        {"reason": REASON, "ids": list(ACCOUNTS)},
    )
