"""A draft is signed by whoever sends it (3 Nov 2026): a deal cycle reply from the AE's mailbox ended "Best,\\nJacob", the
SDR, with the AE's own signature under it. The check puts the sender's name in, or takes the name off when their inbox
signature signs it, and only ever reads the closing block."""
from __future__ import annotations

from gtm.modules.dealcycle import reading
from gtm.modules.dealcycle.senders import SDR_SENDS, role_of, sender_for
from gtm.modules.outreach.message_check import check

REPLY = "Hi Dana,\n\nThanks for the times. Tuesday at 10 works, and I'll coordinate the invite.\n\nBest,\nJacob"


def test_an_ae_sent_reply_signed_by_the_sdr_is_signed_by_the_ae():
    checked = check(REPLY, first_name="Dana", sender_name="Pravalika Jamalpur")
    assert checked.text.endswith("I'll coordinate the invite.\n\nBest,\nPravalika") and "Jacob" not in checked.text
    assert "Signed as Jacob; changed to Pravalika, who sends it" in checked.fixes


def test_when_the_inbox_signature_signs_it_the_wrong_name_comes_off():
    checked = check(REPLY, first_name="Dana", sender_name="Pravalika Jamalpur", signed=True)
    assert checked.text.endswith("I'll coordinate the invite.\n\nBest,") and "Jacob" not in checked.text
    assert "Signed as Jacob; took the name off, as Pravalika's signature signs it" in checked.fixes


def test_one_line_and_bare_name_sign_offs_are_read_too():
    assert check("Hi Dana,\n\nSee you Tuesday.\n\nThanks, Jacob", sender_name="Pravalika").text.endswith("Thanks, Pravalika")
    assert check("Hi Dana,\n\nSee you Tuesday.\n\nJacob David Raudy", sender_name="Pravalika").text.endswith("See you Tuesday.\n\nPravalika")


def test_a_draft_the_sdr_sends_and_signs_is_left_alone():
    checked = check(REPLY, first_name="Dana", sender_name="Jacob David Raudy")
    assert checked.text == REPLY and not any("Signed as" in fix for fix in checked.fixes)


def test_a_name_in_the_body_or_a_plain_sign_off_is_not_a_signature():
    body = "Hi Dana,\n\nJacob will send the invite for Tuesday, and I'll join.\n\nBest Regards"
    checked = check(body, first_name="Dana", sender_name="Pravalika")
    assert "Jacob will send the invite" in checked.text and not any("Signed as" in fix for fix in checked.fixes)


def test_thanking_them_by_name_is_not_signing_as_them():
    assert check("Thanks Dana.", first_name="Dana", sender_name="Jacob").text == "Thanks Dana."
    closing = "Hi Dana,\n\nThe deck is attached.\n\nThanks, Dana"
    assert check(closing, first_name="Dana", sender_name="Jacob").text.endswith("Thanks, Dana")


def test_an_edited_draft_is_flagged_and_its_fix_only_offered():
    checked = reading.check_body(REPLY, "Dana", "Pravalika Jamalpur", "deal.reply", edited=True)
    assert "Signed as Jacob but sent from Pravalika" in checked.flags
    unedited = reading.check_body(REPLY, "Dana", "Pravalika Jamalpur", "deal.reply")
    assert not any("Signed as" in flag for flag in unedited.flags) and unedited.text.endswith("Best,\nPravalika")


class _Deal:
    def __init__(self, ae: object, sdr: object) -> None:
        self.assigned_to_id, self.sdr_id = ae, sdr


def test_each_draft_says_who_sends_it():
    deal = _Deal("ae-id", "sdr-id")
    assert sender_for(deal, "deal.intro_email") == "sdr-id" and role_of(deal, "deal.intro_email") == "SDR" and "deal.intro_email" in SDR_SENDS
    assert sender_for(deal, "deal.reply") == "ae-id" and role_of(deal, "deal.reply") == "AE"
    assert role_of(_Deal(None, "sdr-id"), "deal.reply") == "SDR"  # No AE: the SDR sends it, and the agent is told so.
