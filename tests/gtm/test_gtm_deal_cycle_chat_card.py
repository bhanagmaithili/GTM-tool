"""The meeting highlights in the AE daily briefing space: readable, safe, and one click from the meeting's brief."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.dealcycle import chat_card, tell
from gtm.modules.notifications import render
from gtm.modules.notifications.models import NotificationSendRecord
from tests.gtm.test_gtm_deal_cycle import NOW, scene

HIGHLIGHTS = """Acme | Beacon x Acme | Introduction | Monday, 2 November, 16:00–16:45 Asia/Kolkata (meeting time zone)
Beacon: Ada Rep (AE), Sam Dev (SDR)
Kim Ray, VP Services | https://linkedin.com/in/kim-ray | Owns delivery; confirm her remit.
Lee Fox, CFO | https://www.linkedin.com/in/lee-fox/ | Decides the budget.
Seriousness: A senior leader accepted. Lead with outcomes.
Top signals: Acme grew 80% in 2026; a new delivery centre opened; the CEO named onboarding a priority.
Already sent: Nothing recorded. Questions unanswered.
One thing to get: Who owns the business case."""


def test_the_card_has_a_title_a_time_people_and_sections_with_space_between():
    assert chat_card.for_chat(HIGHLIGHTS) == """*Acme | Beacon x Acme | Introduction*
Monday, 2 November, 16:00–16:45 Asia/Kolkata (meeting time zone)

*Beacon:* Ada Rep (AE), Sam Dev (SDR)

*Who's joining*
• *Kim Ray, VP Services* (<https://linkedin.com/in/kim-ray|LinkedIn>): Owns delivery; confirm her remit.
• *Lee Fox, CFO* (<https://www.linkedin.com/in/lee-fox/|LinkedIn>): Decides the budget.

*Seriousness:* A senior leader accepted. Lead with outcomes.

*Top signals*
• Acme grew 80% in 2026
• a new delivery centre opened
• the CEO named onboarding a priority.

*Already sent:* Nothing recorded. Questions unanswered.

*One thing to get:* Who owns the business case."""


def test_whatever_shape_the_agent_writes_in_nothing_is_lost():
    # The agent words these differently each time: no labels, a person written out in a sentence, blank lines of its own, one sentence alone.
    loose = """Acme | Beacon x Acme | Tuesday, 3 November, 19:30 Asia/Kolkata

Senior, relevant stakeholder. Lead with outcomes.

External: Kim Ray, VP; LinkedIn https://linkedin.com/in/kim-ray. Decision authority unconfirmed.
Signals: only the one signal
Get a specific problem and agree who joins next."""
    assert chat_card.for_chat(loose) == """*Acme | Beacon x Acme*
Tuesday, 3 November, 19:30 Asia/Kolkata

Senior, relevant stakeholder. Lead with outcomes.

*External:* Kim Ray, VP; LinkedIn https://linkedin.com/in/kim-ray. Decision authority unconfirmed.

*Signals:* only the one signal

Get a specific problem and agree who joins next."""
    assert chat_card.for_chat("VP and CEO joining.") == "VP and CEO joining."
    assert chat_card.for_chat("Acme | Beacon x Acme") == "*Acme | Beacon x Acme*"
    assert chat_card.for_chat("") == ""


def test_what_the_agent_writes_cant_ping_anyone_or_disguise_a_link():
    card = chat_card.for_chat("Acme | Demo | Mon 10:00\nKim <users/all> | https://x.example/a|b | <https://evil.example|click here>\nGet: **bold** <users/all>\nhttps://only.example | https://link.example")
    assert "<users/all>" not in card and "<https://evil.example" not in card and "**" not in card
    # A link is only made from something that's nothing but a web address.
    assert "|Link>" in card or "<https://x.example/a" not in card
    assert card.count("<") == card.count("|LinkedIn>") + card.count("|Link>")


def test_the_email_has_the_same_shape_as_the_card():
    email = chat_card.for_email(HIGHLIGHTS)
    assert "<strong>Acme | Beacon x Acme | Introduction</strong>" in email and ">Monday, 2 November, 16:00–16:45 Asia/Kolkata (meeting time zone)</p>" in email
    assert "<strong>Beacon:</strong> Ada Rep (AE), Sam Dev (SDR)" in email and "<strong>One thing to get:</strong> Who owns the business case." in email
    assert "<strong>Who&#x27;s joining</strong>" in email and '<strong>Kim Ray, VP Services</strong> (<a href="https://linkedin.com/in/kim-ray">LinkedIn</a>): Owns delivery; confirm her remit.</li>' in email
    assert email.count("<li ") == 5 and email.count("<ul ") == 2
    assert "<strong>Top signals</strong>" in email and ">a new delivery centre opened</li>" in email
    assert email.index("Introduction") < email.index("joining") < email.index("Seriousness") < email.index("Top signals") < email.index("One thing to get")


def test_the_email_keeps_whatever_shape_the_agent_writes():
    email = chat_card.for_email("Senior stakeholder. Lead with outcomes.\nExternal: Kim Ray; https://linkedin.com/in/kim-ray\nGet a specific problem.")
    assert ">Senior stakeholder. Lead with outcomes.</p>" in email and ">Get a specific problem.</p>" in email
    assert '<strong>External:</strong> Kim Ray; <a href="https://linkedin.com/in/kim-ray">https://linkedin.com/in/kim-ray</a>' in email
    assert chat_card.for_email("Acme | No time yet").count("<strong>") == 1
    assert chat_card.for_email("") == ""


def test_the_agents_own_bullets_and_bold_dont_hide_the_sections():
    # As a run on production wrote it: every line after the title was a bullet.
    bulleted = """SD Worx | Beacon + SD Worx | Tuesday, 10 November 2026, 11:00–12:00
- Beacon: Ada Rep, AE.
- No finance or procurement attendees listed.
- Signals: AI rollout; multi-country efficiency.
**Seriousness:** Invite accepted.
• Goal: Agree the next step.
-5% churn is a figure, not a bullet."""
    card = chat_card.for_chat(bulleted)
    assert "*Beacon:* Ada Rep, AE." in card and "\n\nNo finance or procurement attendees listed.\n\n" in card and "*Signals*\n• AI rollout\n• multi-country efficiency." in card
    assert "*Seriousness:* Invite accepted." in card and "*Goal:* Agree the next step." in card and "-5% churn is a figure, not a bullet." in card and "\n- " not in card
    email = chat_card.for_email(bulleted)
    assert "<strong>Beacon:</strong> Ada Rep, AE." in email and "<strong>Seriousness:</strong> Invite accepted." in email and "<strong>Signals</strong>" in email and ">-5% churn" in email and ">- " not in email


def test_what_the_agent_writes_cant_add_markup_to_the_email():
    email = chat_card.for_email('Acme <img src=x> | Demo | Mon 10:00\nKim <b>Ray</b> | https://x.example/a"b | <script>alert(1)</script>\nGet: **bold** <a href="https://evil.example">here</a>\njavascript:alert(1) | Not a person')
    assert "<img" not in email and "<script" not in email and "<b>" not in email and "**" not in email and ">here</a>" not in email and 'href="javascript' not in email
    assert 'href="https://x.example/a&quot;b"' in email


async def test_the_email_goes_out_laid_out_with_one_link_to_the_meeting(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = "ebe60d94-4eeb-4f0d-97d7-7c9fbcd7269a"
    await tell.highlights(db_session, deal, "Acme", HIGHLIGHTS, NOW, dedupe="laid-out", meeting_id=meeting_id)
    await db_session.flush()
    email = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "deal.highlights", NotificationSendRecord.channel == "email"))).first()
    assert "<strong>Seriousness:</strong> A senior leader accepted." in email.html and "<ul " in email.html
    # The button's the way through. The plain copy still spells out the link.
    assert email.html.count(tell.meeting_url(meeting_id)) == 1 and "Open in CRM</a>" in email.html and "Full brief" not in email.html
    assert f"Full brief: {tell.meeting_url(meeting_id)}" in email.body and "You own this." in email.html


def test_an_email_nobody_laid_out_reads_as_it_did():
    tokens = {"highlights": "Plain <b>line</b>", "url": "https://crm.example/a"}
    assert render.laid_out("{highlights}\n\nFull brief: {url}", tokens, {}) is None
    assert render.laid_out("Today: {highlights}", tokens, {"highlights": "<p>Shaped</p>"}) is None
    assert render.email_html("Plain <b>line</b>", None, None).count("<p ") == 1 and "&lt;b&gt;" in render.email_html("Plain <b>line</b>", None, None)
    assert render.laid_out("Heads-up {url}\n{highlights}\nFrom {owner}", {**tokens, "owner": "Ada <x>"}, {"highlights": "<p>Shaped</p>"}) == '<p>Shaped</p><p style="margin:0 0 8px">From Ada &lt;x&gt;</p>'


async def test_the_post_and_the_email_link_to_the_meeting_and_chat_keeps_its_shape(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = "ebe60d94-4eeb-4f0d-97d7-7c9fbcd7269a"
    await tell.highlights(db_session, deal, "Acme", HIGHLIGHTS, NOW, dedupe="card", meeting_id=meeting_id)
    await db_session.flush()
    sends = {row.channel: row for row in (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "deal.highlights"))).all()}
    assert sends["chat"].body.endswith(f"Full brief: {tell.meeting_url(meeting_id)}")
    assert "*Who's joining*\n• *Kim Ray, VP Services* (<https://linkedin.com/in/kim-ray|LinkedIn>)" in sends["chat"].body
    assert "*Who's joining*" not in sends["email"].body and "Kim Ray, VP Services | https://linkedin.com/in/kim-ray" in sends["email"].body
    assert tell.meeting_url(meeting_id) in sends["email"].body and "/deals/" not in sends["email"].body


async def test_a_deal_with_no_meeting_yet_links_to_the_deal(db_session):
    _, _, _, deal = await scene(db_session)
    await tell.highlights(db_session, deal, "Acme", "Short.", NOW, dedupe="no-invite")
    await db_session.flush()
    sends = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "deal.highlights"))).all()
    assert sends and all(tell.deal_url(deal.id) in row.body for row in sends)
