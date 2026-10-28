"""Role-based access, rebuilt (owner decisions, 2026-10-27): named permissions, personal grants, and an audit log.

- The old all-in-one "manage the team" power is split into manage_users, view_team_scorecards, manage_plan,
  manage_alerts, manage_routing, view_team_mailboxes and manage_knowledge. Each role keeps exactly what it had:
  a role with manage_team gets every part. New: export_data (on for the team roles, off for the agency, which
  isn't in-team), approve_leads and view_audit_log (off; admins have everything).
- ``user_permissions``: a permission given to, or taken from, one person on top of their role. Seeded with the
  owner's choices: user management for John and Raghav, lead approval for them and Annie (Sarthak and Rakesh are
  superadmins). Anyone not found by email is skipped; Settings → Roles & permissions sets it.
- ``access_events``: an append-only log of view-as sessions, permission and user changes, exports, bulk deletes,
  wipes and integration keys. A trigger refuses updates and deletes, and the people it names aren't foreign keys,
  so removing a teammate leaves their entries as they were.

Revision ID: 172
Revises: 171
Create Date: 2026-10-27
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "172"
down_revision = "171"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
SPLIT = ("manage_users", "view_team_scorecards", "manage_plan", "manage_alerts", "manage_routing", "view_team_mailboxes", "manage_knowledge")
ROLES = ("ae", "sdr", "marketing", "agency")
ADDED = (*SPLIT, "export_data", "approve_leads", "view_audit_log")  # the classic app reads none of these
GRANTS = {
    "john@beacon.li": ("manage_users", "approve_leads"),
    "raghav@beacon.li": ("manage_users", "approve_leads"),
    "annie@beacon.li": ("approve_leads", "manage_knowledge"),
}


def upgrade() -> None:
    op.create_table(
        "user_permissions",
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("capability", sa.String(40), primary_key=True),
        sa.Column("allowed", sa.Boolean(), nullable=False),
        sa.Column("updated_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "access_events",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        # No foreign keys: an entry outlives the teammate it names (the trigger would refuse SET NULL).
        sa.Column("actor_id", UUID),
        sa.Column("impersonated_by", UUID),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("target_type", sa.String(40)),
        sa.Column("target_id", sa.String(80)),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_access_events_occurred_at", "access_events", ["occurred_at"])
    op.create_index("ix_access_events_action", "access_events", ["action", "occurred_at"])
    op.execute("""
        CREATE FUNCTION access_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'access_events is append-only'; END $$;
        CREATE TRIGGER access_events_append_only BEFORE UPDATE OR DELETE ON access_events
        FOR EACH ROW EXECUTE FUNCTION access_events_append_only();
    """)

    bind = op.get_bind()
    row = bind.execute(sa.text("SELECT role_permissions FROM workspace_settings WHERE id = 1")).first()
    if row is not None:
        bind.execute(sa.text("UPDATE workspace_settings SET role_permissions = CAST(:d AS json) WHERE id = 1"), {"d": json.dumps(with_new_permissions(row[0]))})
    for email, caps in GRANTS.items():
        user = bind.execute(sa.text("SELECT id FROM users WHERE lower(email) = :e"), {"e": email}).first()
        if user is None:
            continue
        for cap in caps:
            bind.execute(sa.text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, :c, true) ON CONFLICT DO NOTHING"),
                         {"u": user[0], "c": cap})


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS access_events_append_only ON access_events; DROP FUNCTION IF EXISTS access_events_append_only();")
    op.drop_index("ix_access_events_action", table_name="access_events")
    op.drop_index("ix_access_events_occurred_at", table_name="access_events")
    op.drop_table("access_events")
    op.drop_table("user_permissions")
    bind = op.get_bind()
    row = bind.execute(sa.text("SELECT role_permissions FROM workspace_settings WHERE id = 1")).first()
    if row is not None and isinstance(row[0], dict):
        bind.execute(sa.text("UPDATE workspace_settings SET role_permissions = CAST(:d AS json) WHERE id = 1"), {"d": json.dumps(without_new_permissions(row[0]))})


def with_new_permissions(saved: dict | None) -> dict:
    """Each role keeps exactly what it had: manage_team's parts follow it; export_data is on for in-team roles."""
    data = dict(saved or {})
    for role in ROLES:
        flags = dict(data.get(role) or {})
        team = bool(flags.get("manage_team"))
        for key in SPLIT:
            flags.setdefault(key, team)
        flags.setdefault("export_data", role != "agency")
        flags.setdefault("approve_leads", False)
        flags.setdefault("view_audit_log", False)
        data[role] = flags
    return data


def without_new_permissions(saved: dict) -> dict:
    """Takes back exactly what with_new_permissions added, including the entries of roles that had none. A part of
    "manage the team" taken away since then turns the classic all-in-one power off: classic can't give only some of it."""
    data = dict(saved)
    for role in ROLES:
        current = dict(data.get(role) or {})
        flags = {key: value for key, value in current.items() if key not in ADDED}
        if flags.get("manage_team") and not all(current.get(key, True) for key in SPLIT):
            flags["manage_team"] = False
        if flags:
            data[role] = flags
        else:
            data.pop(role, None)
    return data
