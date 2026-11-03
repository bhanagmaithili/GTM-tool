"""The LinkedIn watch list, the post store, and engage items (spec 47.1, 47.3 and 47.8), with the 10 profiles Rakesh approved and What's new.

Revision ID: 238
Revises: 237
Create Date: 2026-11-03

New tables only, and one release row. The watch list starts with the approved seed, all active, read from Rakesh's LinkedIn.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "238"
down_revision = "237"
branch_labels = None
depends_on = None

VERSION = "v4.3-watch-list"
RAKESH = "rakesh@beacon.li"
SEED = (
    ("Srikrishnan Ganesan (Co-founder & CEO)", "srikrishnang", "competitor", "Rocketlane"),
    ("Vignesh Girishankar (Co-founder & CPO)", "vignesh-girishankar", "competitor", "Rocketlane"),
    ("Kenny Scannell (CRO)", "kennyscannell", "competitor", "Rocketlane"),
    ("Vikram Sathyanarayana (Sales leader)", "vikramsathyanarayana", "competitor", "Rocketlane"),
    ("Rao Adavikolanu (CMO)", "rao-adavikolanu", "competitor", "Rocketlane"),
    ("Vignesh Balachandar (Founder's Office, FDE community)", "vignesh-balachandar", "competitor", "Rocketlane"),
    ("Peter Ord (Founder & CEO)", "peterord", "competitor", "GUIDEcx"),
    ("Michael Speranza (CEO)", "michaelsperanza", "competitor", "Kantata"),
    ("DJ Paoni (CEO)", "dj-paoni-a8429a5", "competitor", "Certinia"),
    ("Rod Cherkas (Advisor, author on post-sale teams)", "rodcherkas", "influencer", None),
)
_NOTES = {
    "admin": "Settings → Agents & Workflows → LinkedIn watch list: the competitor and influencer profiles Watchtower reads, at most 10 active, with whose LinkedIn reads them "
    "and a history of every change. Watchtower picks up the list as it is at its next read.",
}


def upgrade() -> None:
    op.create_table(
        "linkedin_watch_profile",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(200), nullable=False, unique=True),
        sa.Column("profile_url", sa.Text(), nullable=False),
        sa.Column("type", sa.String(16), nullable=False),
        sa.Column("company", sa.String(200), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("archived_at", sa.DateTime(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        # Only posts newer than this become My day items: a new or resumed profile's first read is a baseline.
        sa.Column("baseline_at", sa.DateTime(), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(), nullable=True),
        sa.Column("last_status", sa.Text(), nullable=True),
        sa.Column("last_post_url", sa.Text(), nullable=True),
        sa.Column("last_post_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("created_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "linkedin_watch_event",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("profile_id", UUID(as_uuid=True), sa.ForeignKey("linkedin_watch_profile.id", ondelete="CASCADE"), nullable=True),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("actor_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("detail", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_table(
        "linkedin_watch_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reader_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "linkedin_post",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("post_id", sa.String(64), nullable=True, unique=True),
        # The fallback, as one post shows under two ids: the author and the start of the text.
        sa.Column("author_key", sa.String(64), nullable=True, unique=True),
        sa.Column("post_url", sa.Text(), nullable=True),
        sa.Column("author_name", sa.Text(), nullable=True),
        sa.Column("author_url", sa.Text(), nullable=True),
        sa.Column("author_headline", sa.Text(), nullable=True),
        sa.Column("author_company", sa.Text(), nullable=True),
        sa.Column("text_snippet", sa.Text(), nullable=True),
        sa.Column("post_age", sa.String(16), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()),
        # What the classifier says (47.2), once it runs.
        sa.Column("category", sa.String(24), nullable=True),
        sa.Column("sub_type", sa.String(40), nullable=True),
        sa.Column("route", sa.String(16), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=True),
        sa.Column("why", sa.Text(), nullable=True),
        sa.Column("engage_angle", sa.Text(), nullable=True),
        sa.Column("competitor_present", sa.Boolean(), nullable=True),
        sa.Column("competitor_customer", sa.Boolean(), nullable=True),
        sa.Column("classified_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_linkedin_post_first_seen_at", "linkedin_post", ["first_seen_at"])
    op.create_table(
        "post_engagement",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("post_ref", UUID(as_uuid=True), sa.ForeignKey("linkedin_post.id", ondelete="CASCADE"), nullable=False),
        sa.Column("who_name", sa.Text(), nullable=True),
        sa.Column("who_url", sa.Text(), nullable=True),
        sa.Column("who_company", sa.Text(), nullable=True),
        # competitor_comment, influencer_comment, competitor_reaction, signado or rep.
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("comment_snippet", sa.Text(), nullable=True),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("watch_profile_id", UUID(as_uuid=True), sa.ForeignKey("linkedin_watch_profile.id", ondelete="SET NULL"), nullable=True),
        sa.Column("signal_id", UUID(as_uuid=True), sa.ForeignKey("intent_signal.id", ondelete="SET NULL"), nullable=True),
        # Seen in a profile's first read, or before it was added: store and digest only, never a My day item.
        sa.Column("baseline", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("comment_age", sa.String(16), nullable=True),
        sa.Column("seen_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("post_ref", "who_url", "kind", name="uq_post_engagement_who"),
    )
    op.create_table(
        "engage_item",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("post_ref", UUID(as_uuid=True), sa.ForeignKey("linkedin_post.id", ondelete="CASCADE"), nullable=False),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=True),
        # For a list that's one person's, like Rakesh's Thought leadership. Otherwise the account's AE and SDR, as they are when it's shown.
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("route", sa.String(16), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("category", sa.String(24), nullable=True),
        sa.Column("sub_type", sa.String(40), nullable=True),
        sa.Column("high_intent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("deal_risk", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("why", sa.Text(), nullable=True),
        sa.Column("engage_angle", sa.Text(), nullable=True),
        sa.Column("person_name", sa.Text(), nullable=True),
        sa.Column("person_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("closed_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        # commented, reacted, by_hand or too_old.
        sa.Column("closed_how", sa.String(12), nullable=True),
        sa.Column("evidence", JSONB, nullable=True),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # One item per post per account, or per person for a list of their own: an empty slot counts as the same one.
    op.execute("CREATE UNIQUE INDEX uq_engage_item_post ON engage_item (post_ref, company_id, user_id) NULLS NOT DISTINCT")
    op.create_index("ix_engage_item_open", "engage_item", ["closed_at", "company_id"])
    bind = op.get_bind()
    rakesh = bind.execute(sa.text("SELECT id FROM users WHERE lower(email) = :email"), {"email": RAKESH}).scalar()
    now = datetime.utcnow()
    bind.execute(sa.text("INSERT INTO linkedin_watch_settings (id, reader_id, updated_at) VALUES (1, :reader, :now)"), {"reader": rakesh, "now": now})
    for name, slug, kind, company in SEED:
        profile = uuid.uuid4()
        bind.execute(
            sa.text(
                "INSERT INTO linkedin_watch_profile (id, name, slug, profile_url, type, company, active, baseline_at, created_at, created_by_id, updated_at) "
                "VALUES (:id, :name, :slug, :url, :type, :company, true, :now, :now, :by, :now)"
            ),
            {"id": profile, "name": name, "slug": slug, "url": f"https://www.linkedin.com/in/{slug}/", "type": kind, "company": company, "now": now, "by": rakesh},
        )
        bind.execute(
            sa.text("INSERT INTO linkedin_watch_event (id, profile_id, action, actor_id, at, detail) VALUES (:id, :profile, 'add', :by, :now, CAST(:detail AS jsonb))"),
            {"id": uuid.uuid4(), "profile": profile, "by": rakesh, "now": now, "detail": json.dumps({"name": name, "note": "Seeded from the approved list (spec 47.8)."})},
        )
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn watch list', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_engage_item_open", table_name="engage_item")
    op.execute("DROP INDEX IF EXISTS uq_engage_item_post")
    op.drop_table("engage_item")
    op.drop_table("post_engagement")
    op.drop_index("ix_linkedin_post_first_seen_at", table_name="linkedin_post")
    op.drop_table("linkedin_post")
    op.drop_table("linkedin_watch_settings")
    op.drop_table("linkedin_watch_event")
    op.drop_table("linkedin_watch_profile")
