"""Changing things while viewing as someone: Rakesh only (Rakesh, 4 Nov: "View-as with write actions, for Rakesh only").

Revision ID: 286
Revises: 285
Create Date: 2026-11-04

A personal permission, ``view_as_write`` (gtm.platform.view_as), for the user the Deal cycle settings name as Rakesh
(``deal_cycle_settings.rakesh_email``), matched to ``users`` by address. It's by person, never by role: other admins stay
read-only. It isn't one of the capabilities Settings offers, so nobody can give it from the app; adding or removing someone
is a migration.
"""
import sqlalchemy as sa
from alembic import op

revision = "286"
down_revision = "285"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(sa.text(
        "INSERT INTO user_permissions (user_id, capability, allowed, updated_at) "
        "SELECT u.id, 'view_as_write', true, now() FROM users u, deal_cycle_settings s "
        "WHERE nullif(trim(s.rakesh_email), '') IS NOT NULL AND lower(u.email) = lower(trim(s.rakesh_email)) ON CONFLICT DO NOTHING"
    ))  # fmt: skip


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM user_permissions WHERE capability = 'view_as_write'"))
