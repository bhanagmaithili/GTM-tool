"""FAQ suggestions reach the bell and My day: one notification per reviewer, not one per suggestion, and the Suggestions tab says when the daily step last looked."""
from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.faq import notify, service, suggest, zippy
from gtm.modules.inbox import service as inbox
from gtm.modules.inbox.kinds import KINDS, kind_of
from tests.gtm.test_gtm_faq import two_threads
from tests.gtm.test_gtm_outreach import admin_actor, now, rep_actor
from tests.gtm.test_gtm_zippy_faq import item


async def bells(session, user_id=None):
    n = inbox.NOTIFICATIONS.c
    query = select(inbox.NOTIFICATIONS).where(n.type == notify.KIND)
    return list((await session.execute(query.where(n.user_id == user_id) if user_id else query)).all())


def test_the_kind_is_a_needs_action_item_so_it_shows_in_the_bell_and_my_day():
    assert "faq_suggestion" in KINDS and kind_of("faq_suggestion").box == "action"


async def test_the_daily_step_writes_one_notification_for_the_admin_with_the_real_settings_link(db_session):
    admin, rep = await admin_actor(db_session), await rep_actor(db_session)
    await two_threads(db_session, rep)
    assert await suggest.run(db_session, now()) == 1
    rows = await bells(db_session)
    assert [r.user_id for r in rows] == [admin.user_id], "admins review FAQs, a rep without the permission is not told"
    assert rows[0].title == "1 new FAQ suggestion to review" and rows[0].action_payload == {"url": "/settings/faqs?tab=suggestions"}
    shown = await inbox.to_do(db_session, admin.user_id)
    assert [i.kind for i in shown] == ["faq_suggestion"] and shown[0].link == "/settings/faqs?tab=suggestions"


async def test_nothing_found_means_no_notification(db_session):
    await admin_actor(db_session)
    assert await suggest.run(db_session, now()) == 0
    assert await bells(db_session) == []


async def test_an_unread_notification_is_updated_not_repeated(db_session):
    admin = await admin_actor(db_session)
    rep = await rep_actor(db_session)
    await zippy.add(db_session, rep.user_id, [item()], now(), confirmed=False)
    await notify.tell(db_session, now())
    await zippy.add(db_session, rep.user_id, [item("Can Beacon read our shared drive files?", None)], now(), confirmed=False)
    await notify.tell(db_session, now())
    rows = await bells(db_session, admin.user_id)
    assert len(rows) == 1 and rows[0].title == "2 new FAQ suggestions to review"


async def test_a_read_one_is_not_written_again_the_same_day(db_session):
    admin = await admin_actor(db_session)
    rep = await rep_actor(db_session)
    await zippy.add(db_session, rep.user_id, [item()], now(), confirmed=False)
    await notify.tell(db_session, now())
    await db_session.execute(text("UPDATE notifications SET read_at = :now WHERE type = 'faq_suggestion'"), {"now": now()})
    assert await notify.tell(db_session, now()) == 0
    assert len(await bells(db_session, admin.user_id)) == 1


async def test_zippy_adding_tells_the_other_reviewers_but_not_the_person_who_asked(db_session):
    admin = await admin_actor(db_session)
    await zippy.add(db_session, admin.user_id, [item()], now(), confirmed=False)
    assert await notify.tell(db_session, now(), skip=admin.user_id) == 0
    assert await bells(db_session) == []


async def test_the_tab_says_when_the_daily_step_last_ran_and_how_many_it_found(db_session):
    admin, rep = await admin_actor(db_session), await rep_actor(db_session)
    assert (await service.page(db_session, admin)).last_checked is None
    await two_threads(db_session, rep)
    await suggest.run(db_session, now())
    checked = (await service.page(db_session, admin)).last_checked
    assert checked is not None and checked.on == now().date().isoformat() and checked.found == 1
    assert (await service.page(db_session, rep)).last_checked is None, "only the reviewers see it"


async def test_a_failing_step_stores_its_error_and_the_next_clean_run_clears_it(db_session, monkeypatch):
    admin, rep = await admin_actor(db_session), await rep_actor(db_session)

    async def boom(session, when):
        raise RuntimeError("the query broke")

    with monkeypatch.context() as patch:
        patch.setattr(suggest, "_suggest", boom)
        assert await suggest.run(db_session, now()) == 0
    checked = (await service.page(db_session, admin)).last_checked
    assert checked is not None and checked.found == 0 and checked.error == "RuntimeError: the query broke"
    assert len(checked.error) <= suggest.MAX_ERROR
    await two_threads(db_session, rep)
    from gtm.modules.outreach import settings as outreach_settings

    await outreach_settings.save_state(db_session, {suggest.LAST_RUN: "2000-01-01"})
    await suggest.run(db_session, now())
    checked = (await service.page(db_session, admin)).last_checked
    assert checked is not None and checked.error is None and checked.found == 1
