"""Ignored nudges are listed at the end of Review & send with who, when and why; a rep sees their own, an admin everyone's with the per-person counts; Restore puts one back (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.dealcycle import ignored, intake, set_aside
from gtm.modules.dealcycle.vocabulary import DRAFT, SKIPPED
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_deal_card_set_aside import _draft, _ids
from tests.gtm.test_gtm_deal_cycle import NOW, scene

pytestmark = pytest.mark.asyncio


async def _admin(session) -> Actor:
    user = await make_user(session, role="admin", name="Ann Admin", email="ann.ignored@beacon.li")
    return Actor(user_id=user, email="ann.ignored@beacon.li", name="Ann Admin", role="admin")


async def test_an_ignore_is_listed_with_who_when_and_why_and_leaves_an_audit_row(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _draft(db_session, deal, ae.user_id)
    await set_aside.ignore_draft(db_session, ae, row.id, set_aside.IgnoreBody(reason="Already handled outside the CRM"), NOW)
    page = await ignored.listing(db_session, ae, None, NOW + timedelta(hours=1))
    [item] = page.items
    assert (item.kind, item.title, item.who, item.reason, item.can_restore, item.deal) == ("draft", "Thanks", ae.name, "Already handled outside the CRM", True, deal.name) and page.signals == []
    audit = (await db_session.execute(text("SELECT type, content FROM activities WHERE deal_id = :d AND type = 'nudge_ignored'"), {"d": deal.id})).all()
    assert len(audit) == 1 and "Already handled outside the CRM" in audit[0].content


async def test_a_rep_sees_only_their_own_and_an_admin_everyones_with_a_person_filter_and_the_counts(db_session):
    ae, sdr, _, deal = await scene(db_session)
    admin = await _admin(db_session)
    mine, theirs = await _draft(db_session, deal, ae.user_id), await _draft(db_session, deal, sdr.user_id)
    await _draft(db_session, deal, ae.user_id)  # one that is still open, so the share is 1 of 3
    await set_aside.ignore_draft(db_session, ae, mine.id, set_aside.IgnoreBody(reason="Not relevant"), NOW)
    await set_aside.ignore_draft(db_session, sdr, theirs.id, set_aside.IgnoreBody(reason="Deal is dead"), NOW - timedelta(days=10))
    later = NOW + timedelta(days=1)
    assert [one.reason for one in (await ignored.listing(db_session, ae, None, later)).items] == ["Not relevant"]
    assert [one.reason for one in (await ignored.listing(db_session, sdr, None, later)).items] == ["Deal is dead"]
    everyone = await ignored.listing(db_session, admin, None, later)
    assert sorted(one.reason for one in everyone.items) == ["Deal is dead", "Not relevant"] and len(everyone.people) == 2
    only = await ignored.listing(db_session, admin, ae.user_id, later)
    assert [one.reason for one in only.items] == ["Not relevant"]
    by = {signal.person: signal for signal in everyone.signals}
    assert (by[ae.name].last_7, by[ae.name].last_30, by[ae.name].made_30) == (1, 1, 2) and (by[sdr.name].last_7, by[sdr.name].last_30) == (0, 1)


async def test_restore_puts_it_back_open_for_the_one_who_ignored_it_or_an_admin_and_not_for_others(db_session):
    ae, sdr, _, deal = await scene(db_session)
    admin = await _admin(db_session)
    row = await _draft(db_session, deal, ae.user_id)
    await set_aside.ignore_draft(db_session, ae, row.id, set_aside.IgnoreBody(reason="Not relevant"), NOW)
    assert row.status == SKIPPED and row.id not in await _ids(db_session, ae, NOW)
    with pytest.raises(Forbidden):
        await ignored.restore(db_session, sdr, "draft", row.id, NOW)
    await ignored.restore(db_session, admin, "draft", row.id, NOW + timedelta(hours=1))
    await db_session.refresh(row)
    assert (row.status, row.ignored_at, row.ignore_reason) == (DRAFT, None, None) and row.id in await _ids(db_session, ae, NOW + timedelta(hours=1))
    assert (await ignored.listing(db_session, ae, None, NOW)).items == []
    kinds = {kind for (kind,) in (await db_session.execute(text("SELECT type FROM activities WHERE deal_id = :d"), {"d": deal.id})).all()}
    assert {"nudge_ignored", "nudge_restored"} <= kinds
    with pytest.raises(NotFound):
        await ignored.restore(db_session, ae, "draft", row.id, NOW)  # nothing ignored any more


async def test_a_plain_re_trigger_does_not_bring_an_ignored_card_back_and_a_restore_is_the_way(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Thanks", "body": "Hi"}, NOW)
    await set_aside.ignore_draft(db_session, ae, row.id, set_aside.IgnoreBody(reason="Deal is dead"), NOW)
    again = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Thanks", "body": "Hi again"}, NOW + timedelta(hours=2))
    assert again is None
    with pytest.raises(NotFound):
        await ignored.restore(db_session, ae, "draft", (await _draft(db_session, deal, ae.user_id)).id, NOW)  # an open one has no ignore to undo
    await ignored.restore(db_session, ae, "draft", row.id, NOW + timedelta(hours=3))  # restoring the ignored one is the way back
    assert row.status == DRAFT


async def test_admins_see_the_most_used_reasons_and_a_short_other_reason_is_flagged(db_session):
    ae, _, _, deal = await scene(db_session)
    admin = await _admin(db_session)
    for why in ("Not relevant", "Not relevant: they asked us to wait", "Deal is dead", "n/a", "They went with a competitor last week"):
        row = await _draft(db_session, deal, ae.user_id)
        await set_aside.ignore_draft(db_session, ae, row.id, set_aside.IgnoreBody(reason=why), NOW)
    page = await ignored.listing(db_session, admin, None, NOW + timedelta(days=1))
    assert "Not relevant 2" in page.top_reasons and "Other 2" in page.top_reasons and "Deal is dead 1" in page.top_reasons and page.signals[0].reasons == page.top_reasons
    assert {item.reason: item.vague for item in page.items} == {"Not relevant": False, "Not relevant: they asked us to wait": False, "Deal is dead": False, "n/a": True, "They went with a competitor last week": False}
    assert (await ignored.listing(db_session, ae, None, NOW)).top_reasons == ""  # reps don't get the tally
