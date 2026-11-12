"""Steps approved before the wording changed still say "Waiting for Watchtower to send it": the card shows today's words, since Watchtower no longer sends."""
from gtm.modules.linkedin_send.vocabulary import MARKED_NOTE, NOT_SENT_NOTE, WAITING_NOTE, current_note


def test_old_notes_read_as_todays_words():
    assert current_note("Waiting for Watchtower to send it from your LinkedIn.") == WAITING_NOTE
    assert current_note("Not sent yet: Watchtower hasn't sent this in 3 working days. Approve it again, or skip it.") == NOT_SENT_NOTE
    assert "sends this note now" not in MARKED_NOTE


def test_other_notes_are_left_alone():
    assert current_note(None) is None
    assert current_note("Some other note") == "Some other note"
