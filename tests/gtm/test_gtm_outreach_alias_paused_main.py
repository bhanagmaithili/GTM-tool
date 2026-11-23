"""Rakesh, 24 Nov: pausing an outreach inbox blocks that inbox only. Its aliases send through its Google login, so they keep sending while it is PAUSED,
each on its own state and its own limits; while it is warming up or disconnected there is no login to send through and they send nothing."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from gtm.modules.outreach import alias_send, aliases, capacity, inbox_limits, placing, sender
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.vocabulary import outreach_settings
from tests.gtm.test_gtm_alias_parents import ParentsGmail, own_login
from tests.gtm.test_gtm_outreach import make_inbox, rep_actor
from tests.gtm.test_gtm_outreach_aliases import alias_of
from tests.gtm.test_gtm_outreach_sending import approved, fresh, moment, new_step, reachable, scene, tick, workspace_in_utc  # noqa: F401

_i = OutreachInboxRecord
SALES = "ada.sales@beaconli.com"


@pytest.fixture
def gmail() -> ParentsGmail:
    return ParentsGmail()


async def paused_main_with_alias(session, gmail: ParentsGmail):
    rep, main = await own_login(session, gmail)
    await aliases.add(session, rep, gmail, SALES, moment() - timedelta(days=60))
    main.status, main.paused_reason = "paused", "5 bounces in 40 sends this week, over the 3% line."
    await session.flush()
    return rep, main, await alias_of(session, rep, SALES)


async def test_an_alias_of_a_paused_inbox_has_room_and_adds_to_the_reps_capacity_while_the_inbox_has_none(db_session, gmail):
    rep, main, sales = await paused_main_with_alias(db_session, gmail)
    settings = await engine.settings(db_session)
    conf = outreach_settings(settings)
    today = inbox_limits.today_of(conf, moment())
    everything = [main, sales]
    assert inbox_limits.cap_today(main, conf, moment()) == 0 and inbox_limits.room_with_mailbox(main, everything, conf, moment(), today) == 0
    assert inbox_limits.shared_cap(sales, everything, conf, moment()) == int(conf["alias_mailbox_cap"])
    assert 0 < inbox_limits.room_with_mailbox(sales, everything, conf, moment(), today) <= int(conf["alias_mailbox_cap"])
    assert await capacity.daily_capacity(db_session, rep.user_id, settings, moment()) == inbox_limits.cap_today(sales, conf, moment())
    # Its own limits still hold: the alias's daily cap, and the per-mailbox limit the aliases share.
    sales.sent_today, sales.counted_on = inbox_limits.cap_today(sales, conf, moment()), today
    assert inbox_limits.room_with_mailbox(sales, everything, conf, moment(), today) == 0
    sales.sent_today = 0
    sales.daily_cap = None
    await db_session.flush()
    shared = inbox_limits.room_with_mailbox(sales, everything, {**conf, "alias_mailbox_cap": 1}, moment(), today)
    assert shared == 1


async def test_a_paused_inbox_that_is_still_warming_up_carries_no_aliases(db_session, gmail):
    rep, main, sales = await paused_main_with_alias(db_session, gmail)
    main.warmup_started_at = moment() - timedelta(days=2)  # paused before its warm-up was over: still no login cleared to send
    await db_session.flush()
    conf = outreach_settings(await engine.settings(db_session))
    assert inbox_limits.shared_cap(sales, [main, sales], conf, moment()) == 0


async def test_the_alias_of_a_paused_inbox_sends_through_the_inboxs_login_and_the_paused_inbox_sends_nothing(db_session, gmail):
    rep, main, sales = await paused_main_with_alias(db_session, gmail)
    rep, contact, _ = await scene(db_session, [new_step()], rep=rep)
    draft = await approved(db_session, rep, contact, moment())
    assert await placing.plan(db_session, moment()) == 1
    await db_session.flush()
    await fresh(db_session, draft)
    assert draft.status == "scheduled" and draft.outreach_inbox_id == sales.id  # placed on the alias, never on the paused inbox
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert draft.status == "sent" and draft.outreach_inbox_id == sales.id and gmail.tokens == ["access-token"]
    assert gmail.sent[0]["message"]["From"].endswith(f"<{SALES}>")
    await db_session.refresh(main)
    assert main.status == "paused" and main.sent_today == 0 and sales.sent_today == 1


@pytest.mark.parametrize("state", ["disconnected", "warming"])
async def test_the_alias_of_a_disconnected_or_warming_inbox_sends_nothing(db_session, gmail, state):
    rep, main, sales = await paused_main_with_alias(db_session, gmail)
    rep, contact, _ = await scene(db_session, [new_step()], rep=rep)
    draft = await approved(db_session, rep, contact, moment())
    assert await placing.plan(db_session, moment()) == 1
    await db_session.flush()  # placed while the inbox could still carry it
    await fresh(db_session, draft)
    assert draft.status == "scheduled" and draft.outreach_inbox_id == sales.id
    main.status, main.paused_reason = state, None
    if state == "warming":
        main.warmup_started_at = moment() - timedelta(days=2)
    await db_session.flush()
    assert await sender.claim(db_session, moment()) == []  # nothing is picked up for sending, whatever is still placed on the alias
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert gmail.sent == [] and draft.status != "sent"


async def test_an_alias_gmail_refuses_still_pauses_itself_while_its_inbox_is_paused(db_session, gmail):
    rep, main, sales = await paused_main_with_alias(db_session, gmail)
    rep, contact, _ = await scene(db_session, [new_step()], rep=rep)
    draft = await approved(db_session, rep, contact, moment())
    gmail.lists["access-token"] = [item for item in gmail.lists["access-token"] if item["sendAsEmail"] != SALES]
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    await db_session.refresh(sales)
    assert gmail.sent == [] and sales.status == "paused" and sales.paused_reason == f"{alias_send.REFUSED}." and draft.status == "draft"


async def test_another_reps_inboxes_are_untouched_by_a_pause(db_session, gmail):
    rep, main, sales = await paused_main_with_alias(db_session, gmail)
    other = await rep_actor(db_session, inboxes=0)
    theirs = await make_inbox(db_session, other, "grace@beaconli.com")
    their_alias = await make_inbox(db_session, other, "grace.sales@beaconli.com")
    their_alias.kind, their_alias.send_via_inbox_id, their_alias.send_as_address = "alias", theirs.id, their_alias.email
    await db_session.flush()
    conf = outreach_settings(await engine.settings(db_session))
    everyone = (await db_session.scalars(select(_i))).all()
    today = inbox_limits.today_of(conf, moment())
    assert inbox_limits.cap_today(theirs, conf, moment()) > 0 and inbox_limits.room_with_mailbox(theirs, everyone, conf, moment(), today) > 0
    assert inbox_limits.shared_cap(their_alias, everyone, conf, moment()) == int(conf["alias_mailbox_cap"])
    assert theirs.status == their_alias.status == "active" and their_alias.paused_reason is None

