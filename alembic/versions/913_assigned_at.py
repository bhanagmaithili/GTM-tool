"""Accounts, prospects and partner accounts: when the current owner was assigned (feedback item 1: "which accounts are recently assigned").

Revision ID: 913
Revises: 911
Create Date: 2026-11-24

Additive and fully reversible (the downgrade drops the triggers, functions and columns). ``assigned_at`` is nullable, UTC like every other timestamp here,
on ``companies``, ``contacts`` and ``company_workspace`` (Partnerships keeps its AE and SDR there).
  * Two narrow BEFORE triggers per table, no other write touches them: one on INSERT only for a row that arrives with an owner, one on
    ``UPDATE OF`` the AE/SDR columns that fires only when an owner actually changed (WHEN OLD IS DISTINCT FROM NEW). It stamps now when an AE or SDR is
    set to someone new and clears the date when both owners are gone. Taking one owner off does not restamp the other.
  * Backfill, ONE set-based UPDATE ... FROM per table (companies, contacts), no row loop, no ALTER TABLE ... DISABLE TRIGGER, so nothing locks the table beyond
    what an UPDATE takes. Per owned row, the first of: the latest ``audit_log`` change that set an AE or SDR to a person (DISTINCT ON row, companies since 156,
    contacts since 160); ``sdr_assigned_at``; ``created_at`` for a row whose creation the audit log saw and that was never changed to an owner afterwards (owned
    from birth). A row with none of these, i.e. owned before anything recorded it, stays NULL and the lists say "Before tracking".
    company_workspace has no audit history, so its rows start NULL ("Before tracking") and are stamped from now on.
  * Runtime shape: one pass over the owned rows of the table joined to one pass over that table's ``audit_log`` update rows (a DISTINCT ON sort of the rows that
    changed an owner), plus one index probe per owned row on (table_name, row_id) for the birth check. Expect seconds for tens of thousands of rows. The
    UPDATE fires the existing audit and version triggers once per stamped row: one extra ``audit_log`` row ({assigned_at: null -> date}, listed nowhere, see
    ``_UNLISTED_FIELDS``) and ``version`` + 1 each, so a record open in an edit form during the deploy gets one 409 and reloads.
"""
import sqlalchemy as sa
from alembic import op

revision = "913"
down_revision = "911"
branch_labels = None
depends_on = None

OWNERS = {"companies": ("assigned_to_id", "sdr_id"), "contacts": ("assigned_to_id", "sdr_id"), "company_workspace": ("ae_id", "sdr_id")}


def backfill_statements(table: str) -> list[str]:
    """The backfill (one statement per table; a module-level function so the tests can run it on seeded history)."""
    latest = (
        "SELECT DISTINCT ON (row_id) row_id, occurred_at AT TIME ZONE 'UTC' AS at FROM audit_log "
        f"WHERE table_name = '{table}' AND action = 'update' "
        "AND (changes #>> '{assigned_to_id,to}' IS NOT NULL OR changes #>> '{sdr_id,to}' IS NOT NULL) ORDER BY row_id, occurred_at DESC"
    )
    born = f"EXISTS (SELECT 1 FROM audit_log a WHERE a.table_name = '{table}' AND a.row_id = o.id AND a.action = 'insert')"
    return [
        f"UPDATE {table} t SET assigned_at = x.at FROM ("
        f"SELECT o.id, COALESCE(c.at, o.sdr_assigned_at, CASE WHEN {born} THEN o.created_at END) AS at FROM {table} o LEFT JOIN ({latest}) c ON c.row_id = o.id "
        "WHERE o.assigned_to_id IS NOT NULL OR o.sdr_id IS NOT NULL"
        ") x WHERE x.id = t.id AND x.at IS NOT NULL"
    ]


def _function(name: str, ae: str, sdr: str) -> str:
    return f"""
        CREATE OR REPLACE FUNCTION {name}() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.{ae} IS NULL AND NEW.{sdr} IS NULL THEN
                NEW.assigned_at := NULL;
            ELSIF TG_OP = 'INSERT' THEN
                NEW.assigned_at := COALESCE(NEW.assigned_at, now() AT TIME ZONE 'UTC');
            ELSIF (NEW.{ae} IS NOT NULL AND NEW.{ae} IS DISTINCT FROM OLD.{ae})
               OR (NEW.{sdr} IS NOT NULL AND NEW.{sdr} IS DISTINCT FROM OLD.{sdr}) THEN
                NEW.assigned_at := now() AT TIME ZONE 'UTC';
            END IF;
            RETURN NEW;
        END $$;
        """


def upgrade() -> None:
    # Fail fast instead of queueing the whole CRM behind a blocked ALTER/CREATE TRIGGER: if a long write holds the table, this migration errors in 5 s and is retried.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(_function("gtm_stamp_assigned_at", "assigned_to_id", "sdr_id"))
    op.execute(_function("gtm_stamp_partner_assigned_at", "ae_id", "sdr_id"))
    for table, (ae, sdr) in OWNERS.items():
        op.add_column(table, sa.Column("assigned_at", sa.DateTime(), nullable=True))
        if table != "company_workspace":
            for statement in backfill_statements(table):
                op.execute(statement)
        function = "gtm_stamp_partner_assigned_at" if table == "company_workspace" else "gtm_stamp_assigned_at"
        op.execute(f"CREATE TRIGGER trg_{table}_assigned_at_ins BEFORE INSERT ON {table} FOR EACH ROW WHEN (NEW.{ae} IS NOT NULL OR NEW.{sdr} IS NOT NULL) EXECUTE FUNCTION {function}()")
        op.execute(
            f"CREATE TRIGGER trg_{table}_assigned_at_upd BEFORE UPDATE OF {ae}, {sdr} ON {table} FOR EACH ROW "
            f"WHEN (OLD.{ae} IS DISTINCT FROM NEW.{ae} OR OLD.{sdr} IS DISTINCT FROM NEW.{sdr}) EXECUTE FUNCTION {function}()"
        )


def downgrade() -> None:
    for table in OWNERS:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_assigned_at_ins ON {table}")
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_assigned_at_upd ON {table}")
        op.drop_column(table, "assigned_at")
    op.execute("DROP FUNCTION IF EXISTS gtm_stamp_assigned_at()")
    op.execute("DROP FUNCTION IF EXISTS gtm_stamp_partner_assigned_at()")
