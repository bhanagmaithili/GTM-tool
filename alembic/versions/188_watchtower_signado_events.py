"""Watchtower (the Sales Navigator extension), the Signado webhook and event participation.

``salesnav_watch_queue`` is who each AE's extension saves to their Sales Navigator list, ``salesnav_people`` holds each
AE's switches and calibration, and ``salesnav_runs`` logs each sync. ``intent_signal`` gains who a signal is about and
how it was matched; a signal that can't be tied to a watched company waits in ``triage``. ``events`` and
``event_participations`` are the events people go to and which companies take part. The two Studio slots are seeded.

Saves stay off for every AE until someone reviews their calibration, and the weekly event sweep starts switched off.

Revision ID: 188
Revises: 187
Create Date: 2026-10-30
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "188"
down_revision = "187"
branch_labels = None
depends_on = None

SALESNAV = '{"enabled": true, "save_cap": 10, "max_alert_pages": 3, "list_name": "Beacon Watch", "min_delay_s": 20, "max_delay_s": 45}'
EVENT_SWEEPS = '{"weekly_enabled": false}'
# Dates and websites are for someone to add: a wrong guess would send Studio to the wrong edition.
SEEDED_EVENTS = ("TSIA World Envision", "CCO Summit San Francisco", "TSIA World Interact", "Pavilion CCO events")
SLOTS = (
    ("events.participation", "workflow", "6ae517dd097f855ca23d28dc", "Weekly per upcoming event; when an event is added"),
    ("intent.event_page_finder", "agent", "6ae517c2382895b40166e738", "Used inside events.participation"),
)


def _uuid(name: str, *args, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), *args, **kwargs)


def upgrade() -> None:
    op.add_column("sourcing_settings", sa.Column("salesnav", postgresql.JSONB(), nullable=False, server_default=SALESNAV))
    op.add_column("sourcing_settings", sa.Column("event_sweeps", postgresql.JSONB(), nullable=False, server_default=EVENT_SWEEPS))

    op.create_table(
        "salesnav_watch_queue",
        _uuid("id", primary_key=True),
        _uuid("ae_user_id", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        _uuid("contact_id", sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        _uuid("account_company_id", sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        _uuid("deal_id", sa.ForeignKey("deals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("segment", sa.String(16), nullable=False),
        sa.Column("name", sa.String(), nullable=False, server_default=""),
        sa.Column("company", sa.String(), nullable=False, server_default=""),
        sa.Column("linkedin_url", sa.Text(), nullable=False),
        sa.Column("salesnav_url", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_attempt_at", sa.DateTime(), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("segment IN ('active', 'hot', 'client')", name="ck_salesnav_queue_segment"),
        sa.CheckConstraint("status IN ('pending', 'saved', 'already_saved', 'saved_no_list', 'not_found', 'no_save_button', 'failed')", name="ck_salesnav_queue_status"),
        sa.UniqueConstraint("ae_user_id", "contact_id", name="uq_salesnav_queue_ae_contact"),
    )
    op.create_index("ix_salesnav_queue_pending", "salesnav_watch_queue", ["ae_user_id", "created_at"], postgresql_where=sa.text("status = 'pending'"))

    op.create_table(
        "salesnav_people",
        _uuid("user_id", sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("saves_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("calibration", postgresql.JSONB(), nullable=True),
        sa.Column("calibration_at", sa.DateTime(), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(), nullable=True),
        sa.Column("last_client", sa.String(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "salesnav_runs",
        _uuid("id", primary_key=True),
        _uuid("ae_user_id", sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("client", sa.String(), nullable=True),
        sa.Column("alerts_read", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("signals_stored", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicates", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unmatched", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("last_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("ae_user_id", "run_id", name="uq_salesnav_runs_ae_run"),
    )

    op.alter_column("intent_signal", "domain", existing_type=sa.String(), nullable=True)
    for name, target in (("contact_id", "contacts.id"), ("company_id", "companies.id"), ("ae_user_id", "users.id")):
        op.add_column("intent_signal", _uuid(name, sa.ForeignKey(target, ondelete="SET NULL"), nullable=True))
    for name in ("signal_key", "person", "title", "company_name", "salesnav_type", "kind", "monitor", "time_text"):
        op.add_column("intent_signal", sa.Column(name, sa.String(), nullable=True))
    for name in ("person_url", "headline", "company_url"):
        op.add_column("intent_signal", sa.Column(name, sa.Text(), nullable=True))
    op.add_column("intent_signal", sa.Column("captured_at", sa.DateTime(), nullable=True))
    op.add_column("intent_signal", sa.Column("triage", sa.String(12), nullable=True))
    op.create_check_constraint("ck_intent_signal_triage", "intent_signal", "triage IS NULL OR triage IN ('unmatched', 'candidate', 'dismissed')")
    op.create_index("uq_intent_signal_salesnav_key", "intent_signal", ["ae_user_id", "signal_key"], unique=True, postgresql_where=sa.text("source = 'salesnav'"))
    op.create_index("uq_intent_signal_signado_key", "intent_signal", ["signal_key"], unique=True, postgresql_where=sa.text("source = 'signado'"))
    op.create_index("ix_intent_signal_triage", "intent_signal", ["triage", "created_at"], postgresql_where=sa.text("triage IS NOT NULL"))

    op.create_table(
        "events",
        _uuid("id", primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("website", sa.Text(), nullable=True),
        sa.Column("location", sa.String(), nullable=True),
        sa.Column("date_start", sa.Date(), nullable=True),
        sa.Column("date_end", sa.Date(), nullable=True),
        sa.Column("edition_year", sa.Integer(), nullable=True),
        sa.Column("beacon_attending", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("beacon_people", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), nullable=False, server_default="{}"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("last_swept_at", sa.DateTime(), nullable=True),
        _uuid("last_run_id", sa.ForeignKey("studio_run_log.id", ondelete="SET NULL"), nullable=True),
        sa.Column("pre_alerts_sent", postgresql.ARRAY(sa.Integer()), nullable=False, server_default="{}"),
        _uuid("created_by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.execute("CREATE UNIQUE INDEX uq_events_name_year ON events (lower(name), coalesce(edition_year, 0))")
    op.create_index("ix_events_date_start", "events", ["date_start"])

    op.create_table(
        "event_participations",
        _uuid("id", primary_key=True),
        _uuid("event_id", sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        _uuid("company_id", sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        _uuid("deal_id", sa.ForeignKey("deals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("edition_year", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("event_date", sa.String(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("matched_on", sa.String(), nullable=True),
        sa.Column("matched_text", sa.Text(), nullable=True),
        sa.Column("confirmed", sa.Boolean(), nullable=False, server_default=sa.true()),
        # Kept, so the next sweep doesn't bring back a match someone threw out.
        sa.Column("rejected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("captured_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('sponsor', 'exhibitor', 'speaker', 'attendee_company', 'partner')", name="ck_event_participations_role"),
        sa.UniqueConstraint("event_id", "company_id", "edition_year", "role", name="uq_event_participations"),
    )
    op.create_index("ix_event_participations_company", "event_participations", ["company_id"])

    connection = op.get_bind()
    for name in SEEDED_EVENTS:
        connection.execute(sa.text("INSERT INTO events (id, name) VALUES (gen_random_uuid(), :name) ON CONFLICT DO NOTHING"), {"name": name})
    for key, kind, studio_id, schedule in SLOTS:
        connection.execute(
            sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:key, :kind, :studio_id, true, :schedule) ON CONFLICT (key) DO NOTHING"),
            {"key": key, "kind": kind, "studio_id": studio_id, "schedule": schedule},
        )


def downgrade() -> None:
    op.execute("DELETE FROM studio_job_slots WHERE key IN ('events.participation', 'intent.event_page_finder')")
    op.drop_table("event_participations")
    op.drop_table("events")
    op.drop_index("ix_intent_signal_triage", table_name="intent_signal")
    op.drop_index("uq_intent_signal_signado_key", table_name="intent_signal")
    op.drop_index("uq_intent_signal_salesnav_key", table_name="intent_signal")
    op.drop_constraint("ck_intent_signal_triage", "intent_signal", type_="check")
    for name in ("triage", "captured_at", "person_url", "headline", "company_url", "signal_key", "person", "title", "company_name", "salesnav_type", "kind", "monitor", "time_text", "contact_id", "company_id", "ae_user_id"):
        op.drop_column("intent_signal", name)
    # Signals with no company can't survive the column becoming required again.
    op.execute("DELETE FROM intent_signal WHERE domain IS NULL")
    op.alter_column("intent_signal", "domain", existing_type=sa.String(), nullable=False)
    op.drop_table("salesnav_runs")
    op.drop_table("salesnav_people")
    op.drop_table("salesnav_watch_queue")
    op.drop_column("sourcing_settings", "event_sweeps")
    op.drop_column("sourcing_settings", "salesnav")
