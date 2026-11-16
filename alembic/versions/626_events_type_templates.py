"""Events: a checklist template for roundtables and webinars, and the optional format label (E4, G-21; 16 Nov).

Revision ID: 626
Revises: 615
Create Date: 2026-11-16

Adds events.format (a free label such as Fireside chat or Dinner; it never changes the type or the template) and seeds the checklist template rows
for the roundtable and webinar types. Template rows only: no event is created, changed or given items. A type that already has stored rows is left
alone, and a key the type already holds is skipped, so running it twice adds nothing. The tradeshow type is untouched (it keeps the default list in
code). The number and parent are placeholders: Build re-parents it on its train.
"""
import uuid

import sqlalchemy as sa
from alembic import op

revision = "626"
down_revision = "615"
branch_labels = None
depends_on = None

_P, _Q, _U, _A, _C, _D = "Proposed", "Qualified", "Quoted", "Approved", "Confirmed", "Done"
# stage, key, label, group, offset days (before the event; negative: after), required, owner function, owner kind
_ROUNDTABLE = [
    (_P, "fit_summary", "Read the fit summary: which of our accounts and people suit this roundtable", "Decision", None, False, "events", "marketing"),
    (_P, "expected_cost", "Record the expected cost: venue, room, catering and speaker costs", "Decision", None, True, "events", "marketing"),
    (_Q, "venue_shortlist", "Shortlist venues or rooms and hold a date", "Venue", None, True, "events", "marketing"),
    (_Q, "speaker_shortlist", "Shortlist the speakers, host or moderator", "Speakers", None, False, "events", "marketing"),
    (_U, "venue_quote", "Get the venue and catering quote and attach it", "Venue", None, True, "events", "marketing"),
    (_U, "guest_target", "Set the guest target and the account list to invite", "Guests", None, False, "events", "sales"),
    (_A, "venue_booked", "Book the venue or room and attach the confirmation", "Venue", None, True, "events", "marketing"),
    (_C, "speakers_confirmed", "Speakers and host confirmed, with their bios and topics", "Speakers", 21, True, "events", "marketing"),
    (_C, "guest_invites", "Prepare the guest invites (drafts for the owner to approve; nothing is sent from here)", "Guests", 28, False, "events", "marketing"),
    (_C, "guest_rsvps", "Chase the replies and keep the guest list current", "Guests", 7, False, "events", "sales"),
    (_C, "agenda", "Agree the agenda, the topics and the time for each", "Agenda", 14, False, "content", "marketing"),
    (_C, "catering", "Order the catering and note dietary needs", "Venue", 7, False, "events", "marketing"),
    (_C, "room_setup", "Room set-up: seating, screen or audio, name cards", "Venue", 3, False, "events", "marketing"),
    (_C, "run_sheet", "Day-of run sheet shared with the host, speakers and team", "Day of", 2, True, "events", "marketing"),
    (_D, "thank_you_drafts", "Draft thank-you notes to the guests (the rep sends them)", "Follow-up", -1, False, "events", "sales"),
    (_D, "follow_up_tasks", "Record each guest's next step and give it an owner", "Follow-up", -3, False, "events", "sales"),
    (_D, "debrief", "Hold the debrief and record what we heard", "After", -2, False, "events", "marketing"),
    (_D, "review", "Review the cost against the results", "After", -14, False, "events", "marketing"),
]
_WEBINAR = [
    (_P, "fit_summary", "Read the fit summary: the audience we want and which accounts it reaches", "Decision", None, False, "events", "marketing"),
    (_P, "expected_cost", "Record the expected cost: platform, promotion and speaker costs, if any", "Decision", None, True, "events", "marketing"),
    (_Q, "topic_and_date", "Agree the topic, the audience and the date", "Plan", None, True, "content", "marketing"),
    (_Q, "platform", "Choose the webinar platform and set up the session", "Platform", None, True, "events", "marketing"),
    (_U, "budget_confirmed", "Costs listed and within the budget", "Decision", None, False, "events", "marketing"),
    (_A, "speakers_hosts", "Confirm the speakers and the host, with their bios", "Speakers", None, True, "events", "marketing"),
    (_C, "registration_page", "Registration page live and tested", "Registration", 28, True, "demand_gen", "marketing"),
    (_C, "promotion_drafts", "Draft the promotion emails and posts (drafts only; the owner approves before anything goes out)", "Promotion", 25, False, "content", "marketing"),
    (_C, "invite_list", "Build the invite list from the accounts and people we want", "Promotion", 21, False, "demand_gen", "sales"),
    (_C, "reminders", "Set up the reminders for registrants (a day and an hour before)", "Promotion", 7, False, "demand_gen", "marketing"),
    (_C, "slides", "Slides and any demo ready", "Content", 5, False, "content", "marketing"),
    (_C, "dry_run", "Dry run with the speakers and host", "Day of", 3, True, "events", "marketing"),
    (_C, "recording_setup", "Recording set up and tested", "Day of", 2, False, "events", "marketing"),
    (_D, "recording_published", "Edit the recording and publish it", "Follow-up", -3, False, "content", "marketing"),
    (_D, "follow_up_attendees", "Draft the follow-up to attendees (the rep sends it)", "Follow-up", -2, False, "events", "sales"),
    (_D, "follow_up_no_shows", "Draft the follow-up to registrants who did not attend, with the recording", "Follow-up", -2, False, "events", "sales"),
    (_D, "debrief", "Hold the debrief and record attendance and leads", "After", -5, False, "events", "marketing"),
    (_D, "review", "Review the cost against the results", "After", -14, False, "events", "marketing"),
]
_TEMPLATES = {"roundtable": _ROUNDTABLE, "webinar": _WEBINAR}


def upgrade() -> None:
    op.add_column("events", sa.Column("format", sa.String(length=40), nullable=True))
    bind = op.get_bind()
    for event_type, rows in _TEMPLATES.items():
        have = {row[0] for row in bind.execute(sa.text("SELECT key FROM event_checklist_templates WHERE type = :t"), {"t": event_type})}
        if have:  # Settings already holds rows for this type: they stand
            continue
        for sort, (stage, key, label, group, offset, required, function, kind) in enumerate(rows):
            bind.execute(
                sa.text(
                    "INSERT INTO event_checklist_templates (id, type, stage, key, label, \"group\", offset_days, owner_function, required, owner_kind, sort, workspace) "
                    "VALUES (:id, :type, :stage, :key, :label, :group, :offset, :function, :required, :kind, :sort, 'sales')"
                ),
                {"id": uuid.uuid4(), "type": event_type, "stage": stage, "key": key, "label": label, "group": group, "offset": offset, "function": function, "required": required, "kind": kind, "sort": sort},
            )


def downgrade() -> None:
    bind = op.get_bind()
    for event_type, rows in _TEMPLATES.items():
        for _stage, key, label, *_rest in rows:
            bind.execute(sa.text("DELETE FROM event_checklist_templates WHERE type = :t AND key = :key AND label = :label"), {"t": event_type, "key": key, "label": label})
    op.drop_column("events", "format")
