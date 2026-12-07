"""Sorting a reply: a bounce is read by its status code, an automatic reply by its headers, subject or sender, and a real reply is cut down to what the person wrote and labelled (the phrase rules never reach the auto-lead confidence on a positive guess)."""
from __future__ import annotations

from datetime import date

from gtm.modules.email_replies import classify

TODAY = date(2026, 12, 4)


def test_a_bounce_is_hard_soft_or_our_side_by_its_status_code():
    assert classify.bounce_kind("Diagnostic-Code: smtp; 550 5.1.1 user unknown") == "hard_bounce"
    assert classify.bounce_kind("Status: 5.1.10 recipient not found") == "hard_bounce" and classify.bounce_kind("5.2.1 mailbox disabled") == "hard_bounce"
    assert classify.bounce_kind("452 4.2.2 over quota") == "soft_bounce" and classify.bounce_kind("552 5.2.2 mailbox full") == "soft_bounce"
    assert classify.bounce_kind("550 5.7.1 blocked as spam by policy") == "our_side" and classify.bounce_kind("421 5.4.5 daily user sending limit exceeded") == "our_side"
    assert classify.bounce_kind("something nobody can read") == "soft_bounce"  # never a removal on a guess


def test_an_automatic_reply_is_found_by_header_subject_or_sender_and_out_of_office_reads_its_date_and_the_person_named():
    assert classify.is_automatic({"Auto-Submitted": "auto-replied"}, "Re: hi", "jo@x.com") and not classify.is_automatic({"Auto-Submitted": "no"}, "Re: hi", "jo@x.com")
    assert classify.is_automatic({"Precedence": "bulk"}, "x", "jo@x.com") and classify.is_automatic({"X-Autoreply": "yes"}, "x", "jo@x.com")
    assert classify.is_automatic({}, "Automatic reply: Intro", "jo@x.com") and classify.is_automatic({}, "Abwesenheit: Intro", "jo@x.com") and classify.is_automatic({}, "x", "no-reply@x.com")
    assert classify.is_automatic({}, "x", "support@acme.zendesk.com") and not classify.is_automatic({}, "Re: Intro", "jo@x.com")
    kind, back, names = classify.auto_kind("I am out of the office until 8 Dec with no email access.", "Out of office", TODAY)
    assert (kind, back, names) == ("ooo", date(2026, 12, 8), None)
    kind, back, names = classify.auto_kind("I'm away from the office. For anything urgent please contact Priya Shah.", "Automatic reply", TODAY)
    assert (kind, names) == ("ooo_other", "Priya Shah")
    assert classify.auto_kind("Jo is no longer with Acme. Please write to info@acme.com.", "Automatic reply", TODAY)[0] == "left_company"
    assert classify.auto_kind("We received your request, ticket 4411.", "[Ticket 4411] Received", TODAY)[0] == "auto_other"


def test_a_real_reply_is_cut_to_what_the_person_wrote():
    mail = "Sure, does Thursday work?\n\nThanks,\nJo\n\nOn Mon, 1 Dec 2026, Alex wrote:\n> Would you like a demo?\n> Alex"
    assert classify.new_text(mail) == "Sure, does Thursday work?"
    assert classify.new_text("> quoted\nYes please\n-- \nJo Lee, VP") == "Yes please" and classify.new_text("Sent from my iPhone") == ""
    assert classify.preview("Line one.\n\nLine two.\nLine three.") == "Line one. Line two."


def test_the_phrase_rules_label_a_reply_and_a_positive_one_never_reaches_the_auto_lead_confidence():
    got = {text: classify.label_by_rules(text) for text in ("Please remove me from your list.", "Not a priority for us right now.", "Reach out in Q2.", "Sure, does Thursday work?", "Sounds good, tell me more.", "What does pricing look like?", "Talk to our VP Delivery instead.", "Hmm ok")}
    assert [(k[:20], v.label) for k, v in got.items()] == [("Please remove me fro", "remove"), ("Not a priority for u", "not_interested"), ("Reach out in Q2.", "not_now"), ("Sure, does Thursday ", "meeting"), ("Sounds good, tell me", "interested"), ("What does pricing lo", "question"), ("Talk to our VP Deliv", "wrong_person"), ("Hmm ok", "unclear")]
    assert got["Please remove me from your list."].confidence >= 90 and got["Sure, does Thursday work?"].basis == "Sure, does Thursday work?"
    assert max(v.confidence for v in got.values() if v.label in ("interested", "meeting")) < classify.AUTO_THRESHOLD


def test_a_connected_labeller_decides_and_one_that_breaks_or_answers_nonsense_falls_back_to_the_rules():
    try:
        classify.LABELLER = lambda text: classify.Label("meeting", 92, "Does Thursday work?")
        assert classify.label_of("anything") == classify.Label("meeting", 92, "Does Thursday work?", "ai")
        classify.LABELLER = lambda text: classify.Label("banana", 99, "x")
        assert classify.label_of("Not interested.").by == "rules"
        classify.LABELLER = lambda text: (_ for _ in ()).throw(RuntimeError("Studio is down"))
        assert classify.label_of("Please remove me.").label == "remove"
    finally:
        classify.LABELLER = None


def test_the_three_checks_run_in_order_and_the_first_match_decides():
    bounce = classify.classify(sender="mailer-daemon@x.com", subject="Undeliverable", headers={}, text="550 5.1.1 user unknown", today=TODAY, is_bounce_report=True)
    assert (bounce.check, bounce.kind) == ("bounce", "hard_bounce")
    auto = classify.classify(sender="jo@x.com", subject="Out of office", headers={}, text="Back on 9 Dec.", today=TODAY, is_bounce_report=False)
    assert (auto.check, auto.kind, auto.away_until) == ("auto", "ooo", date(2026, 12, 9))
    real = classify.classify(sender="jo@x.com", subject="Re: Intro", headers={}, text="Not interested, thanks.\n\nOn Mon Alex wrote:\n> hi", today=TODAY, is_bounce_report=False)
    assert (real.check, real.label.label) == ("real", "not_interested")
