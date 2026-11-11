"""A Deal cycle card clears itself once the rep has acted on its deal (Rakesh, 11 Nov 2026): one rule for every rep, SQL only, never reopening."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.dealcycle import drafts, rep_acted, store, views
from gtm.modules.dealcycle.models import DealDraftRecord, ReminderRecord
from gtm.modules.dealcycle.vocabulary import DRAFT, ITEM_DRAFT
from tests.gtm.factories import add_activity, make_user
from tests.gtm.test_gtm_deal_cycle import NOW, meeting, scene


async def _card(session, deal, sender, *, to=("dana@buyer.example",), thread=None, status=DRAFT) -> DealDraftRecord:
    row = DealDraftRecord(
        id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.mom", channel="email", sender_id=sender, to_emails=list(to), cc_emails=[], subject="Thanks", body="Hi Dana,\n\nThanks.\n\nBest,\nAda", thread_id=thread,
        status=status, attachments=[], ae_checklist=[], flags=[], created_at=NOW, updated_at=NOW,
    )  # fmt: skip
    session.add(row)
    await session.commit()
    await _on(session)
    return row


async def _sent(session, deal, ae, when, *, to="dana@buyer.example", thread=None):
    return await add_activity(session, deal_id=deal.id, type="email", source="gmail", email_from="ada@beacon.li", email_to=to, created_by_id=ae.user_id, created_at=when, **({"metadata": {"gmail_thread_id": thread}} if thread else {}))


async def _on(session) -> None:
    (await store.settings_of(session)).clear_on_activity = True
    await session.commit()


async def _state(session, row) -> str:
    await session.refresh(row)
    return row.status


async def test_a_later_email_to_someone_on_the_card_clears_it_with_the_sentence(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    reminder = ReminderRecord(deal_id=deal.id, item_type=ITEM_DRAFT, item_id=str(row.id), label="Draft waiting", pre_meeting=False, clock_from=NOW, steps_sent=[], created_at=NOW)
    db_session.add(reminder)
    await db_session.commit()
    activity = await _sent(db_session, deal, ae, NOW + timedelta(hours=5))
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 1
    await db_session.refresh(row)
    await db_session.refresh(reminder)
    assert (row.status, row.resolved_activity_id) == ("resolved", activity)
    assert row.resolved_reason.startswith("Ada emailed ") and row.resolved_reason.endswith(f"on {(NOW + timedelta(hours=5)).day} {(NOW + timedelta(hours=5)):%b}")
    assert reminder.resolved_at is not None and reminder.resolved_reason == "rep_acted"
    assert row.id not in {card.id for card in (await views.page(db_session, ae, rep_id=None, now=NOW + timedelta(days=1))).cards}
    page = await views.page(db_session, ae, rep_id=None, now=NOW + timedelta(days=1))
    assert [(card.status, card.resolved_note) for card in page.sent] == [("resolved", row.resolved_reason)]


async def test_mail_between_teammates_or_before_the_card_does_not_clear_it(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    await _sent(db_session, deal, ae, NOW + timedelta(hours=2), to="sam@beacon.li")  # internal only
    await _sent(db_session, deal, ae, NOW - timedelta(days=8))  # to the card's recipient, but long before
    await _sent(db_session, deal, ae, NOW - timedelta(hours=2), to="other@buyer.example")  # before the card, to someone else
    await _sent(db_session, deal, ae, NOW + timedelta(hours=3), to="someone@else.example")  # nobody on the card or the deal
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0
    assert await _state(db_session, row) == DRAFT


async def test_an_email_to_the_cards_recipient_in_the_day_before_counts_unless_they_wrote_back(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    await _sent(db_session, deal, ae, NOW - timedelta(hours=3))
    assert await rep_acted.run(db_session, NOW + timedelta(hours=1)) == 1
    assert await _state(db_session, row) == "resolved"
    ae2, _, _, deal2 = await scene(db_session)
    replied = await _card(db_session, deal2, ae2.user_id)
    await _sent(db_session, deal2, ae2, NOW - timedelta(hours=5))
    await add_activity(db_session, deal_id=deal2.id, type="email", source="gmail", email_from="dana@buyer.example", email_to="ada@beacon.li", created_at=NOW - timedelta(hours=2))
    assert await rep_acted.run(db_session, NOW + timedelta(hours=1)) == 0  # they wrote back, so the draft is a reply
    assert await _state(db_session, replied) == DRAFT


async def test_an_email_days_before_the_card_leaves_a_fresh_nudge_open(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    await _sent(db_session, deal, ae, NOW - timedelta(days=4, hours=14))  # the ABBYY case: 4.6 days before
    await _sent(db_session, deal, ae, NOW - timedelta(hours=25))
    assert await rep_acted.run(db_session, NOW + timedelta(hours=1)) == 0
    assert await _state(db_session, row) == DRAFT


async def test_reopen_puts_a_cleared_card_and_its_reminder_back_and_it_does_not_clear_again_on_old_activity(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    reminder = ReminderRecord(deal_id=deal.id, item_type=ITEM_DRAFT, item_id=str(row.id), label="Draft waiting", pre_meeting=False, clock_from=NOW, steps_sent=[], created_at=NOW)
    db_session.add(reminder)
    await db_session.commit()
    await _sent(db_session, deal, ae, NOW + timedelta(hours=5))
    cleared_at = NOW + timedelta(days=1)
    assert await rep_acted.run(db_session, cleared_at) == 1
    await db_session.refresh(reminder)
    assert reminder.resolved_at is not None
    later = cleared_at + timedelta(days=1)
    assert await rep_acted.reopen(db_session, "draft", row.id, later) is True
    await db_session.commit()
    await db_session.refresh(row)
    await db_session.refresh(reminder)
    assert (row.status, row.resolved_reason, row.resolved_at) == (DRAFT, None, cleared_at)
    assert (reminder.resolved_at, reminder.resolved_reason, reminder.clock_from) == (None, None, later)
    assert await rep_acted.reopen(db_session, "draft", row.id, later) is False  # already open
    assert await rep_acted.run(db_session, later + timedelta(hours=1)) == 0  # the old email does not clear it again
    await _sent(db_session, deal, ae, later + timedelta(hours=2))
    assert await rep_acted.run(db_session, later + timedelta(days=1)) == 1


async def test_a_note_by_someone_outside_the_team_is_listed_but_never_clears_and_field_edits_count_only_for_the_stage_next_step_dates_amount(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    outsider = await make_user(db_session, role="admin", name="Rae Boss", email="rae@beacon.li")
    await add_activity(db_session, deal_id=deal.id, type="note", source="manual", created_by_id=outsider, created_at=NOW + timedelta(hours=1))
    await add_activity(db_session, deal_id=deal.id, type="field_change", source="system", created_by_id=ae.user_id, created_at=NOW + timedelta(hours=2), content="Description updated")
    found = await rep_acted.find(db_session, NOW + timedelta(days=1))
    assert [(hit.rule, hit.flag_only) for hit in found] == [("other_person_acted", True)]
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0
    assert await _state(db_session, row) == DRAFT
    await add_activity(db_session, deal_id=deal.id, type="field_change", source="system", created_by_id=ae.user_id, created_at=NOW + timedelta(hours=3), content="Next step updated: send the pack")
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 1


async def test_a_call_or_note_by_the_team_clears_it_but_not_by_a_stranger_or_the_system(db_session):
    ae, sdr, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    await add_activity(db_session, deal_id=deal.id, type="note", source="system", created_by_id=ae.user_id, created_at=NOW + timedelta(hours=1), content="Merged")
    await add_activity(db_session, deal_id=deal.id, type="call", source="manual", created_by_id=(await make_user(db_session, role="ae", name="Zed Other", email="zed@beacon.li")), created_at=NOW + timedelta(hours=1))
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0
    await add_activity(db_session, deal_id=deal.id, type="call", source="manual", created_by_id=sdr.user_id, created_at=NOW + timedelta(hours=2))
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 1
    await db_session.refresh(row)
    assert row.resolved_reason.startswith("Sam logged a call on ")


async def test_a_deal_that_closed_after_the_card_clears_it_but_one_closed_before_does_not(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    deal.stage, deal.stage_entered_at = "closed_lost", NOW - timedelta(days=2)
    await db_session.commit()
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0
    deal.stage_entered_at = NOW + timedelta(hours=4)
    await db_session.commit()
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 1
    await db_session.refresh(row)
    assert row.resolved_reason.startswith("The deal moved to ")


async def test_a_stage_move_by_the_rep_clears_it_and_one_by_the_system_does_not(db_session):
    from gtm.modules.deals.models import StageHistoryRecord

    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    db_session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal.id, from_stage="demo_scheduled", to_stage="demo_done", changed_by_id=None, changed_at=NOW + timedelta(hours=1)))
    await db_session.commit()
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0
    db_session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal.id, from_stage="demo_scheduled", to_stage="demo_done", changed_by_id=ae.user_id, changed_at=NOW + timedelta(hours=2)))
    await db_session.commit()
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 1
    assert await _state(db_session, row) == "resolved"


async def test_snoozed_and_ignored_cards_are_left_and_reopen_sticks_until_something_new_happens(db_session):
    ae, _, _, deal = await scene(db_session)
    snoozed = await _card(db_session, deal, ae.user_id)
    snoozed.snoozed_until = NOW + timedelta(days=5)
    ignored = await _card(db_session, deal, ae.user_id, status="skipped")
    await db_session.commit()
    await _sent(db_session, deal, ae, NOW + timedelta(hours=1))
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0
    assert (await _state(db_session, snoozed), await _state(db_session, ignored)) == (DRAFT, "skipped")
    snoozed.snoozed_until = None
    await db_session.commit()
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 1
    again = NOW + timedelta(days=2)
    await drafts.reopen(db_session, ae, snoozed.id, again)
    await db_session.refresh(snoozed)
    assert (snoozed.status, snoozed.resolved_reason) == (DRAFT, None)
    assert await rep_acted.run(db_session, again + timedelta(hours=1)) == 0  # the same old email does not clear it again
    await _sent(db_session, deal, ae, again + timedelta(hours=2))
    assert await rep_acted.run(db_session, again + timedelta(days=1)) == 1


async def test_the_live_pass_does_nothing_while_the_setting_is_off_but_the_dry_run_still_lists(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    (await store.settings_of(db_session)).clear_on_activity = False
    await db_session.commit()
    await _sent(db_session, deal, ae, NOW + timedelta(hours=5))
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0
    assert await _state(db_session, row) == DRAFT
    assert [hit.rule for hit in await rep_acted.find(db_session, NOW + timedelta(days=1))] == ["email"]  # the sweep's list does not need the switch
    await _on(db_session)
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 1


async def test_the_reopen_tool_lists_resolved_cards_by_time_or_id_and_nothing_else(db_session):
    from gtm.tools import reopen_resolved_cards

    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    await _card(db_session, deal, ae.user_id)  # still open: never listed
    await _sent(db_session, deal, ae, NOW + timedelta(hours=5))
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 2
    assert [item[1].id for item in await reopen_resolved_cards.find(db_session, NOW + timedelta(hours=1), {row.id})] == [row.id]
    assert len(await reopen_resolved_cards.find(db_session, NOW + timedelta(days=2), None)) == 0
    assert len(await reopen_resolved_cards.find(db_session, NOW, None)) == 2


async def test_auto_notices_filed_as_activity_never_count_as_the_rep_working(db_session):
    """11 Nov 2026: a Gmail emoji reaction ("X reacted via Gmail") cleared Altera's draft as if Pravalika had emailed."""
    ae, _, _, deal = await scene(db_session)
    row = await _card(db_session, deal, ae.user_id)
    for hours, content, subject in (
        (1, "Ada Rep reacted via Gmail", "Re: Beacon overview"),
        (2, "Ada has accepted this invitation.", "Accepted: Beacon demo"),
        (3, "I am away until Monday.", "Automatic reply: Beacon overview"),
    ):
        await add_activity(db_session, deal_id=deal.id, type="email", source="personal_email_sync", email_from="ada@beacon.li", email_to="dana@buyer.example", email_subject=subject, content=content, created_by_id=ae.user_id, created_at=NOW + timedelta(hours=hours))
    await add_activity(db_session, deal_id=deal.id, type="note", source="personal_email_sync", content="Ada Rep reacted via Gmail", created_by_id=ae.user_id, created_at=NOW + timedelta(hours=4))
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0
    assert await _state(db_session, row) == DRAFT
    await _sent(db_session, deal, ae, NOW + timedelta(hours=6))  # a real email still clears it
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 1


async def _nudge(session, deal, sender, meeting_id, key):
    row = await _card(session, deal, sender)
    row.prompt_key, row.meeting_id = key, meeting_id
    await session.commit()
    return row


async def test_an_accepted_invite_clears_the_day_before_not_accepted_nudge_but_not_other_cards(db_session):
    """12 Nov 2026 (Rakesh): a prospect accepting the invite settles the nudge that asks them to; follow-ups, declines and reactions never do."""
    ae, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal, attendees=[{"email": "dana@acme.example", "name": "Dana Lee", "response": "needsAction"}])
    ask = await _nudge(db_session, deal, ae.user_id, meeting_id, "deal.followup_not_accepted")
    other = await _nudge(db_session, deal, ae.user_id, meeting_id, "deal.followup_accepted")
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0
    later = NOW + timedelta(hours=6)
    await db_session.execute(text("UPDATE meetings SET updated_at = :at, attendees = CAST(:a AS jsonb) WHERE id = :id"), {"at": later, "id": meeting_id, "a": json.dumps([{"email": "dana@acme.example", "name": "Dana Lee", "response": "declined"}])})
    await db_session.commit()
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0  # declined
    await db_session.execute(text("UPDATE meetings SET attendees = CAST(:a AS jsonb) WHERE id = :id"), {"id": meeting_id, "a": json.dumps([{"email": "dana@acme.example", "name": "Dana Lee", "response": "accepted"}])})
    await db_session.commit()
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 1
    await db_session.refresh(ask)
    assert ask.resolved_reason == f"Invite accepted by Dana on {later.day} {later:%b}"
    assert await _state(db_session, other) == DRAFT


async def test_an_accepted_notice_email_clears_the_nudge_only_from_the_prospect_after_the_card(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    ask = await _nudge(db_session, deal, ae.user_id, meeting_id, "deal.followup_not_accepted")
    await add_activity(db_session, deal_id=deal.id, type="email", source="personal_email_sync", email_from="ada@beacon.li", email_to="dana@acme.example", email_subject="Accepted: Intro", created_by_id=ae.user_id, created_at=NOW + timedelta(hours=1))  # ours
    await add_activity(db_session, deal_id=deal.id, type="email", source="personal_email_sync", email_from="dana@acme.example", email_to="ada@beacon.li", email_subject="Declined: Intro", created_by_id=ae.user_id, created_at=NOW + timedelta(hours=2))
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 0
    await add_activity(db_session, deal_id=deal.id, type="email", source="personal_email_sync", email_from="dana@acme.example", email_to="ada@beacon.li", email_subject="Accepted: Intro", created_by_id=ae.user_id, created_at=NOW + timedelta(hours=3))
    assert await rep_acted.run(db_session, NOW + timedelta(days=1)) == 1
    await db_session.refresh(ask)
    assert ask.resolved_reason.startswith("Invite accepted by ")
