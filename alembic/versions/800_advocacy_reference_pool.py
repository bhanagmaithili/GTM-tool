"""The reference pool (D41): customers who may be a reference, requests for one, the use log, and the Advocacy Agent's Studio slot (off).

Revision ID: 800
Revises: 799
Create Date: 2026-11-17

Marketing only. Three new tables; no existing table changes. The slot ``marketing.advocacy.reference_pool`` is seeded OFF with no Studio id: nothing is asked of an agent until an admin
sets the id and turns the slot on in Settings and the reference switch on in the Marketing settings map. Nothing is sent to a customer from the CRM. The number is a placeholder until Build
renumbers it onto its train (stacked on 736, the client-permission change chain).
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "800"
down_revision = "799"
branch_labels = None
depends_on = None

SLOT = "marketing.advocacy.reference_pool"



def upgrade() -> None:
    op.create_table(
        "advocacy_reference_pool",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(12), server_default="in_pool", nullable=False),
        sa.Column("contact_name", sa.String(200)),
        sa.Column("contact_title", sa.String(200)),
        sa.Column("contact_email", sa.String(320)),
        sa.Column("industry", sa.String(120)),
        sa.Column("region", sa.String(60)),
        sa.Column("use_cases", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("times_used", sa.Integer(), server_default="0", nullable=False),
        sa.Column("calls_given", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_used_on", sa.Date()),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ux_advocacy_reference_pool_account", "advocacy_reference_pool", ["account_id"], unique=True)
    op.create_table(
        "advocacy_reference_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("requested_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("for_account_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL")),
        sa.Column("need", sa.Text(), nullable=False),
        sa.Column("industry", sa.String(120)),
        sa.Column("region", sa.String(60)),
        sa.Column("use_case", sa.String(120)),
        sa.Column("status", sa.String(16), server_default="proposed", nullable=False),
        sa.Column("agent_run_id", postgresql.UUID(as_uuid=True)),
        sa.Column("agent_message", sa.Text()),
        sa.Column("candidates", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("advocacy_reference_pool.id", ondelete="SET NULL")),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_at", sa.DateTime()),
        sa.Column("decision_note", sa.Text()),
        sa.Column("ask_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("advocacy_asks.id", ondelete="SET NULL")),
        sa.Column("call_meeting_id", postgresql.UUID(as_uuid=True)),
        sa.Column("call_given_on", sa.Date()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_advocacy_reference_requests_status", "advocacy_reference_requests", ["status", "created_at"])
    op.create_index("ix_advocacy_reference_requests_owner", "advocacy_reference_requests", ["owner_id", "status"])
    op.create_table(
        "advocacy_reference_uses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("request_id", sa.Uuid(), sa.ForeignKey("advocacy_reference_requests.id", ondelete="CASCADE"), nullable=False),
        sa.Column("pool_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("advocacy_reference_pool.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("body", sa.Text()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_advocacy_reference_uses_request", "advocacy_reference_uses", ["request_id", "created_at"])
    op.create_index("ix_advocacy_reference_uses_pool", "advocacy_reference_uses", ["pool_id", "created_at"])
    op.get_bind().execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:k, 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"), {"k": SLOT})


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM studio_job_slots WHERE key = :k"), {"k": SLOT})
    op.drop_table("advocacy_reference_uses")
    op.drop_table("advocacy_reference_requests")
    op.drop_table("advocacy_reference_pool")
