"""gtm platform: feature flags, row audit log, version bumping.

Additive only; the legacy app keeps working unchanged.

- ``feature_flags`` switches pilot users onto rebuilt modules.
- ``audit_log`` plus ``gtm_audit_row()`` record every change to audited tables,
  whoever wrote it. Tables opt in with a trigger in their module's migration.
- ``gtm_bump_version()`` increments a ``version`` column when a row changes, so
  edits from any writer can be detected with optimistic concurrency.

Revision ID: 155
Revises: 154
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "155"
down_revision = "154"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "feature_flags",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("enabled_for_all", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("roles", postgresql.ARRAY(sa.String()), nullable=False, server_default="{}"),
        sa.Column("user_ids", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("table_name", sa.String(), nullable=False),
        sa.Column("row_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("changes", postgresql.JSONB(), nullable=True),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("action IN ('insert', 'update', 'delete')", name="ck_audit_log_action"),
    )
    op.create_index("ix_audit_log_row", "audit_log", ["table_name", "row_id", sa.text("occurred_at DESC")])

    # Trigger arguments name columns to leave out of the diff (noisy or bulky).
    op.execute(
        """
        CREATE OR REPLACE FUNCTION gtm_audit_row() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            old_row jsonb;
            new_row jsonb;
            diff jsonb := '{}'::jsonb;
            col text;
            actor uuid := nullif(current_setting('gtm.actor_id', true), '')::uuid;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                INSERT INTO audit_log (table_name, row_id, action, actor_id)
                VALUES (TG_TABLE_NAME, NEW.id, 'insert', actor);
                RETURN NULL;
            ELSIF TG_OP = 'DELETE' THEN
                INSERT INTO audit_log (table_name, row_id, action, actor_id)
                VALUES (TG_TABLE_NAME, OLD.id, 'delete', actor);
                RETURN NULL;
            END IF;
            old_row := to_jsonb(OLD);
            new_row := to_jsonb(NEW);
            FOR col IN SELECT jsonb_object_keys(new_row) LOOP
                CONTINUE WHEN col = ANY (TG_ARGV);
                IF (old_row -> col) IS DISTINCT FROM (new_row -> col) THEN
                    diff := diff || jsonb_build_object(
                        col, jsonb_build_object('from', old_row -> col, 'to', new_row -> col)
                    );
                END IF;
            END LOOP;
            IF diff <> '{}'::jsonb THEN
                INSERT INTO audit_log (table_name, row_id, action, changes, actor_id)
                VALUES (TG_TABLE_NAME, NEW.id, 'update', diff, actor);
            END IF;
            RETURN NULL;
        END $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION gtm_bump_version() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW IS DISTINCT FROM OLD THEN
                NEW.version := OLD.version + 1;
            END IF;
            RETURN NEW;
        END $$;
        """
    )

    op.execute(
        """
        INSERT INTO feature_flags (key, description)
        VALUES ('accounts_v2', 'Rebuilt Accounts list and record pages (pilot).')
        ON CONFLICT (key) DO NOTHING;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS gtm_bump_version()")
    op.execute("DROP FUNCTION IF EXISTS gtm_audit_row()")
    op.drop_index("ix_audit_log_row", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("feature_flags")
