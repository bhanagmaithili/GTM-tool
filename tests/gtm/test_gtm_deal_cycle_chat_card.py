"""The meeting highlights in the AE daily briefing space: readable, safe, and one click from the meeting's brief."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.dealcycle import chat_card, tell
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
