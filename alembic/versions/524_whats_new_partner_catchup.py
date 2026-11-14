"""What's new for Partnerships: My numbers, and one catch-up of the Sales improvements of 4-14 Nov (group D, 14 Nov).

Revision ID: 524
Revises: 523
Create Date: 2026-11-14

No schema change: two What's new rows with a "partner" note only. About 45 Sales rows (migrations 300-508) carry rep notes but no partner key; the features on shared pages
(Review & send, Sequences, Prospects, My day, Meetings) are the same pages under /partners, so one catch-up row says so in plain words instead of 45 rows. The Re-enrich note
is folded in (bundle E2 makes Re-enrich pick Partnerships' own prospecting setting and adds no migration). Weekly Sales Review, the Marketing dashboard and LinkedIn history are
not for Partnerships by decision, so they are not mentioned. Number and parent are placeholders: Deploy renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "524"
down_revision = "523"
branch_labels = None
depends_on = None

ROWS = [
    {
        "version": "v5.24-ptr-mine",
        "title": "Partnerships: your own My numbers",
        "note": (
            "Insights has a new My numbers page, only yours. It counts people at partner accounts that you called, emailed or messaged on LinkedIn, calls and how many connected, emails, LinkedIn touches and how many were accepted, "
            "who answered you (positive and negative), and the partner meetings booked and held for your accounts. Pick the period at the top. Your outreach shows the sent, replies, positive, negative and meetings funnel of the partner campaigns you send, "
            "then your partner deals by stage and what is waiting on you (drafts, overdue tasks, people to review, accounts with no campaign). Nothing from Sales is counted. These are actuals: there is no personal partner target yet."
        ),
        "sims": {"partner-my-numbers": ["partner"]},
    },
    {
        "version": "v5.25-ptr-catch",
        "title": "Partnerships has the Sales improvements of 4-14 November",
        "note": (
            "The pages you work in at /partners are the same pages Sales uses, so what Sales got in the last weeks works on your partner campaigns and people. In Review & send: Find their LinkedIn for a step with no address, Is this them? with the LinkedIn name and headline, "
            "WhatsApp, iMessage and video steps as a card with Mark sent (counted on their own), the waiting card with End campaign or Keep waiting and a reason for every start date, attachments, send later and send slots. "
            "On a person: the LinkedIn profile as a plain link in a new tab, fixing a phone, email or LinkedIn on the page, Add prospect, and the Designation and Industry text boxes. On Prospects, By account has checkboxes. "
            "In a campaign: Preview with a real person and a test email to yourself, kept previews, Write with AI, taking out or moving several people at once (only into Partnerships campaigns), the tone of each reply, and Validate flagged emails with no daily limit, 50 at a time with progress. "
            "Re-enrich now looks up a phone, LinkedIn and email for everyone you select, shows what it could cost first, and for a Partnerships campaign uses Partnerships' own prospecting setting. "
            "Meetings open on the list with a time zone per person, My day keeps stale meetings, and activity lists have search and a channel filter. "
            "Not for Partnerships: Weekly Sales Review, the Marketing dashboard, LinkedIn history and the lead inbox."
        ),
        "sims": {
            "partner-sales-catchup-review": ["partner"],
            "partner-sales-catchup-campaigns": ["partner"],
            "partner-sales-catchup-email-checks": ["partner"],
        },
    },
]


def upgrade() -> None:
    for row in ROWS:
        op.get_bind().execute(
            sa.text(
                "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
                "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
            ),
            {"id": uuid.uuid4(), "version": row["version"], "at": datetime(2026, 11, 14), "title": row["title"], "notes": json.dumps({"partner": row["note"]}), "ids": json.dumps(list(row["sims"])), "personas": json.dumps(row["sims"])},
        )


def downgrade() -> None:
    for row in ROWS:
        op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": row["version"]})
