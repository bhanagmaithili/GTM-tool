"""A follow-up's reminder says the note it was set with ("Set a follow-up" on Prospects, or a call's follow-up)."""
from datetime import datetime, timedelta
from uuid import uuid4

from app.services.prospect_reminders import notes_set_with, reminder_body


def test_the_note_comes_from_the_reminder_due_with_the_follow_up():
    jane, raj, mo = uuid4(), uuid4(), uuid4()
    due = datetime(2026, 11, 3, 10, 0)
    reminders = [  # newest first, as the job reads them
        (jane, "Send the case study", due + timedelta(seconds=20)),
        (jane, "An older note for the same time", due),
        (raj, "Call back next week", due - timedelta(days=2)),  # set with an earlier follow-up, since moved
        (mo, "   ", due),
    ]
    assert notes_set_with({jane: due, raj: due, mo: due}, reminders) == {jane: "Send the case study"}


def test_the_reminder_says_the_note_then_the_last_call():
    assert reminder_body("Send the case study", "Asked for pricing") == "Send the case study · Last call: Asked for pricing"
    # A call's follow-up already carries its notes.
    assert reminder_body("Follow-up call: Interested · wants a demo", "wants a demo") == "Follow-up call: Interested · wants a demo"
    assert reminder_body(None, " Asked for pricing ") == "Asked for pricing"
    assert reminder_body(None, None) == "Time to follow up with this prospect."
