"""Rep tags: a rep's own labels on accounts and people, private or shared with the team (R13, 14 Nov).

Revision ID: 474
Revises: 472
Create Date: 2026-11-14

A tag on an account reaches its people by lookup, nothing is copied: ``rep_tag_links`` rows hold the account or the person; ``rep_tag_exclusions``
holds "this person doesn't carry the account's tag". 472 is the train head at the time; Build renumbers in landing order.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "474"
down_revision = "472"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "rep_tags",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("owner_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("shared", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ux_rep_tags_owner_name", "rep_tags", ["owner_id", sa.text("lower(name)")], unique=True)
    op.create_table(
        "rep_tag_links",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tag_id", UUID, sa.ForeignKey("rep_tags.id", ondelete="CASCADE"), nullable=False),
        sa.Column("company_id", UUID, sa.ForeignKey("companies.id", ondelete="CASCADE")),
        sa.Column("contact_id", UUID, sa.ForeignKey("contacts.id", ondelete="CASCADE")),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("(company_id IS NULL) <> (contact_id IS NULL)", name="ck_rep_tag_links_one_target"),
    )
    op.create_index("ux_rep_tag_links_company", "rep_tag_links", ["tag_id", "company_id"], unique=True, postgresql_where=sa.text("company_id IS NOT NULL"))
    op.create_index("ux_rep_tag_links_contact", "rep_tag_links", ["tag_id", "contact_id"], unique=True, postgresql_where=sa.text("contact_id IS NOT NULL"))
    op.create_index("ix_rep_tag_links_company", "rep_tag_links", ["company_id"], postgresql_where=sa.text("company_id IS NOT NULL"))
    op.create_index("ix_rep_tag_links_contact", "rep_tag_links", ["contact_id"], postgresql_where=sa.text("contact_id IS NOT NULL"))
    op.create_table(
        "rep_tag_exclusions",
        sa.Column("tag_id", UUID, sa.ForeignKey("rep_tags.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("contact_id", UUID, sa.ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_rep_tag_exclusions_contact", "rep_tag_exclusions", ["contact_id"])


def downgrade() -> None:
    op.drop_table("rep_tag_exclusions")
    op.drop_table("rep_tag_links")
    op.drop_table("rep_tags")
