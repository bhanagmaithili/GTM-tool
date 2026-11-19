"""Partner parity (bundle E3): manual touches (WhatsApp, iMessage, video pitch), the waiting card and bulk take out / move, in Partnerships.
Each runs on a partner account's people with the same rep also working a Sales campaign, so a test proves both that it works and that nothing crosses."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import actions, page, waiting_actions
from gtm.modules.outreach.waiting_actions import WaitingItem, WaitingItems
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import removal
from gtm.modules.sequences import bulk, enroll, views
from gtm.modules.sequences.bulk_schemas import PeopleBulkIn, PeopleMoveIn
from gtm.modules.sequences.manage import _store
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import EnrollIn
from gtm.platform import workspace
from gtm.platform.errors import NotFound, Unprocessable
from tests.gtm.partner_parity import partner_rep, partner_side, sales_side
from tests.gtm.test_gtm_hand_touch_steps import activities, runs_of, touch
from tests.gtm.test_gtm_outreach import draft_of, email_step, enrolled, now, person, sequence_with, soon
from tests.gtm.test_gtm_sequence_bulk import _fresh, _in
from tests.gtm.test_gtm_partner_outreach import _partner_company

_e = EnrollmentRecord


def _groups(seen) -> set:
    return {one.id for name in ("due_today", "overdue", "upcoming", "needs_you", "approved") for one in getattr(seen, name)}


# ---- manual touches ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["whatsapp", "imessage", "video_pitch"])
async def test_a_partner_hand_touch_is_a_card_and_mark_sent_logs_one_touch_and_moves_on(db_session, kind):
    rep = await partner_rep(db_session)
    side = await partner_side(db_session, rep, "Dana", steps=[touch(kind), email_step(2)], phone="+14155550100")
    assert await runs_of(db_session, side.enrollment) == [(kind, "waiting", None, False)]
    draft = await draft_of(db_session, side.contact)
    assert (draft.workspace, draft.channel, draft.status) == ("partner", kind, "draft")
    assert draft.id in _groups(await page.build(db_session, rep, None, None, soon()))
    with pytest.raises(Unprocessable, match="You send this one yourself"):
        await actions.approve(db_session, rep, draft.id, now())
    await actions.mark_sent(db_session, rep, draft.id, now())
    logged = await activities(db_session, side.contact)
    assert len(logged) == 1 and logged[0][:3] == (kind, kind, "campaign") and logged[0][4] == "true"
    assert await runs_of(db_session, side.enrollment) == [(kind, "done", "sent", False), ("email", "waiting", None, False)]


async def test_the_touches_line_and_the_card_list_count_each_workspaces_own_and_never_the_other(db_session):
    rep = await partner_rep(db_session)
    partner = await partner_side(db_session, rep, "Pia", steps=[touch("whatsapp")], phone="+14155550100")
    sales = await sales_side(db_session, rep, "Sam", steps=[touch("whatsapp"), touch("imessage").model_copy(update={"wait_amount": 0})], phone="+14155550101")
    pdraft, sdraft = await draft_of(db_session, partner.contact), await draft_of(db_session, sales.contact)
    assert (pdraft.workspace, sdraft.workspace) == ("partner", "sales")
    assert await page.hand_touches_for(db_session, rep, None, soon()) == 1  # Sales, as before: only its own WhatsApp
    assert pdraft.id not in _groups(await page.build(db_session, rep, None, None, soon())) and sdraft.id in _groups(await page.build(db_session, rep, None, None, soon()))
    workspace.scope(db_session, workspace.PARTNER)
    assert await page.hand_touches_for(db_session, rep, None, soon()) == 1
    seen = await page.build(db_session, rep, None, None, soon())
    assert pdraft.id in _groups(seen) and sdraft.id not in _groups(seen)


# ---- the waiting card ---------------------------------------------------------------------------------------------------------------

async def _queue(session, rep, count: int = 5):
    """A rep whose inboxes hold 2 a day: the rest of `count` are queued, waiting for room, all at partner accounts."""
    await _store(session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 2}})
    workspace.scope(session, workspace.PARTNER)
    sequence = await sequence_with(session, rep, [email_step()], name="Partner waiting")
    company = await _partner_company(session, "Infosys", ae=rep.user_id)
    people = [await person(session, rep, company, name, assigned_to_id=None) for name in ("One", "Two", "Three", "Four", "Five")[:count]]
    await enroll.enroll(session, rep, sequence, EnrollIn(prospect_ids=people))
    queued = list((await session.scalars(select(_e).where(_e.status == "queued").order_by(_e.id))).all())
    return queued, company


async def test_the_waiting_card_on_the_partner_page_says_why_and_holds_back_a_sales_rows(db_session):
    rep = await partner_rep(db_session, inboxes=1)
    queued, _company = await _queue(db_session, rep)
    chosen = now() - timedelta(days=1)
    queued[0].start_reason, queued[0].enrolled_at, queued[0].start_after, queued[0].enrolled_by = "nurture", chosen, chosen + timedelta(days=90), rep.user_id
    queued[1].start_after = now() + timedelta(days=10)
    await db_session.flush()
    shown = await page.build(db_session, rep, None, None, now())
    notes = {one.enrollment_id: one.note for one in shown.starting_later}
    assert notes[queued[0].id].startswith("Their campaign finished with no reply and you chose Nurture on")
    assert notes[queued[1].id] == f"Starts on {now() + timedelta(days=10):%d %b}."
    assert shown.waiting_for_room == len(queued) - 2
    workspace.scope(db_session, workspace.SALES)  # the same rep's Sales page shows none of it
    sales_page = await page.build(db_session, rep, None, None, now())
    assert (sales_page.starting_later, sales_page.waiting_held, sales_page.waiting_for_room) == ([], [], 0)


async def test_end_campaign_and_keep_waiting_work_on_partner_people_by_the_reps_own_click(db_session):
    rep, other = await partner_rep(db_session, inboxes=1), await partner_rep(db_session, inboxes=1)
    queued, company = await _queue(db_session, rep)
    await not_a_fit.mark(db_session, await db_session.get(AccountRecord, company), "Too small", rep.user_id, now())
    await db_session.flush()
    held = (await page.build(db_session, rep, None, None, now())).waiting_held
    assert len(held) == len(queued)
    item = lambda one: WaitingItem(enrollment_id=one.enrollment_id, key=one.key)  # noqa: E731
    assert (await waiting_actions.end(db_session, other, WaitingItems(items=[item(held[0])]), now())).done == 0  # not their person
    assert (await waiting_actions.keep(db_session, rep, WaitingItems(items=[item(held[0])]), now())).done == 1
    assert held[0].enrollment_id not in {one.enrollment_id for one in (await page.build(db_session, rep, None, None, now())).waiting_held}
    assert (await waiting_actions.end(db_session, rep, WaitingItems(items=[item(one) for one in held[1:]]), now())).done == len(held) - 1
    statuses = {row.id: row.status for row in (await db_session.scalars(select(_e))).all()}
    assert statuses[held[0].enrollment_id] == "queued" and all(statuses[one.enrollment_id] == "removed" for one in held[1:])


# ---- bulk take out / move ----------------------------------------------------------------------------------------------------------

async def _two_partner_campaigns(session):
    rep = await partner_rep(session)
    workspace.scope(session, workspace.PARTNER)
    company = await _partner_company(session, "Infosys", ae=rep.user_id)
    old = await sequence_with(session, rep, [email_step(), email_step(2)], name="Partner first touch")
    new = await sequence_with(session, rep, [email_step(), email_step(3)], name="Partner second look")
    return rep, company, old, new


async def test_several_partner_people_are_taken_out_and_the_rest_stay(db_session):
    rep, company, old, _new = await _two_partner_campaigns(db_session)
    people = [await person(db_session, rep, company, name, assigned_to_id=None) for name in ("Dana", "Mo", "Kim")]
    rows = [await enrolled(db_session, rep, old, who) for who in people]
    result = await bulk.take_out(db_session, rep, old, PeopleBulkIn(enrollment_ids=[rows[0].id, rows[1].id]))
    assert (result.done, result.left) == (2, [])
    assert [(await _fresh(db_session, row.id)).status for row in rows] == ["removed", "removed", rows[2].status]
    again = await bulk.take_out(db_session, rep, old, PeopleBulkIn(enrollment_ids=[rows[0].id]))
    assert again.done == 0 and again.left[0].reason == bulk.ALREADY_OUT


async def test_a_partner_move_starts_step_one_of_the_other_partner_campaign_with_the_same_rep(db_session):
    rep, company, old, new = await _two_partner_campaigns(db_session)
    dana = await person(db_session, rep, company, "Dana", assigned_to_id=None)
    was = await enrolled(db_session, rep, old, dana)
    check = await bulk.move_check(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))
    assert (check.done, check.to_sequence) == (1, "Partner second look")
    result = await bulk.move(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))
    assert result.done == 1 and result.left == []
    assert (await _fresh(db_session, was.id)).status == "removed"
    now_in = await _in(db_session, dana, new)
    assert now_in.status in ("active", "queued") and now_in.sender_id == was.sender_id and now_in.moved_from_enrollment_id == was.id and now_in.workspace == "partner"
    assert (await views.people(db_session, rep, old, None, None)).items[0].moved_note == "Moved to Partner second look"


async def test_a_partner_move_cannot_pick_a_sales_campaign_and_a_sales_move_cannot_pick_a_partner_one(db_session):
    rep, company, old, _new = await _two_partner_campaigns(db_session)
    dana = await person(db_session, rep, company, "Dana", assigned_to_id=None)
    was = await enrolled(db_session, rep, old, dana)
    workspace.scope(db_session, workspace.SALES)
    sales_sequence = await sequence_with(db_session, rep, [email_step()], name="Sales outbound")
    workspace.scope(db_session, workspace.PARTNER)
    with pytest.raises(NotFound):
        await bulk.move_check(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=sales_sequence))
    with pytest.raises(NotFound):
        await bulk.move(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=sales_sequence))
    assert (await _fresh(db_session, was.id)).status == was.status and await _in(db_session, dana, sales_sequence) is None
    # Sales, unchanged: a Sales move inside Sales works, and a partner target is not found.
    workspace.scope(db_session, workspace.SALES)
    sales = await sales_side(db_session, rep, "Sam")
    other_sales = await sequence_with(db_session, rep, [email_step()], name="Sales second")
    sales_was = sales.enrollment
    assert (await bulk.move(db_session, rep, sales.sequence, PeopleMoveIn(enrollment_ids=[sales_was.id], to_sequence_id=other_sales))).done == 1
    with pytest.raises(NotFound):
        await bulk.move_check(db_session, rep, sales.sequence, PeopleMoveIn(enrollment_ids=[sales_was.id], to_sequence_id=old))


async def test_a_partner_move_still_holds_do_not_contact_and_someone_elses_people(db_session):
    rep, company, old, new = await _two_partner_campaigns(db_session)
    opted = await person(db_session, rep, company, "Mo", assigned_to_id=None)
    was = await enrolled(db_session, rep, old, opted)
    (await db_session.get(ProspectRecord, opted)).do_not_contact = True
    await db_session.flush()
    result = await bulk.move(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))
    assert result.done == 0 and result.left[0].reason and (await _fresh(db_session, was.id)).status == was.status
    stranger = await partner_rep(db_session)
    assert (await bulk.take_out(db_session, stranger, old, PeopleBulkIn(enrollment_ids=[was.id]))).left[0].reason.endswith(removal.OWN)  # the same rule in Partnerships: whoever added them, the rep it sends as, or an admin (R3.2)
