"""Send later (Rakesh, 6 Nov 2026): an email approved for a date and time the rep picked, for prospect emails and deal-cycle replies."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.dealcycle import drafts, intake
from gtm.modules.dealcycle.vocabulary import APPROVED, DRAFT, SENT
from gtm.modules.outreach import actions, send_later
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.errors import Conflict, Unprocessable
from tests.gtm.deal_cycle_helpers import FakeTokens, FakeWorkspace
from tests.gtm.test_gtm_deal_cycle import NOW, allow, connected, scene as deal_scene
from tests.gtm.test_gtm_outreach_sending import FakeGmail, fresh, moment, reachable, scene, tick, workspace_in_utc, written  # noqa: F401


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


def test_only_a_sensible_future_time_is_taken():
    now = datetime(2026, 11, 6, 12, 0)
    assert send_later.when(None, now) is None
    aware = datetime(2026, 11, 9, 9, 0, tzinfo=timezone(timedelta(hours=-8)))
    assert send_later.when(aware, now) == datetime(2026, 11, 9, 17, 0)  # kept as the naive UTC the database uses
    assert send_later.when(datetime(2026, 11, 7, 9, 0), now) == datetime(2026, 11, 7, 9, 0)
    for bad in (now, now + timedelta(minutes=4), now - timedelta(days=1), now + timedelta(days=91)):
        with pytest.raises(Unprocessable):
            send_later.when(bad, now)


async def test_approving_for_later_keeps_it_back_until_then_and_places_it_no_earlier(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana", "Quick question")
    later = moment() + timedelta(days=3)
    card = await actions.approve(db_session, rep, draft.id, moment(), later)
    assert card.send_after is not None and card.status == "approved"
    assert (await tick(db_session, gmail, moment()))["sent"] == 0 and gmail.sent == []
    await fresh(db_session, draft)
    assert draft.send_after == later and draft.status in ("approved", "scheduled")
    # However the day's slots fall, it is never placed before the time they picked.
    assert draft.scheduled_for is None or draft.scheduled_for >= later


async def test_approving_without_a_time_goes_as_soon_as_it_can(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana", "Quick question")
    await actions.approve(db_session, rep, draft.id, moment())
    assert (await tick(db_session, gmail, moment()))["sent"] == 1
    await fresh(db_session, draft)
    assert draft.send_after is None and draft.status == "sent"


async def test_unapprove_cancels_it_and_send_now_overrides_it(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana", "Quick question")
    await actions.approve(db_session, rep, draft.id, moment(), moment() + timedelta(days=3))
    await actions.unapprove(db_session, rep, draft.id, moment())
    await fresh(db_session, draft)
    assert (draft.status, draft.send_after, draft.scheduled_for) == ("draft", None, None)
    # Approved for later, then Send now: it goes now, and the time is gone.
    await actions.approve(db_session, rep, draft.id, moment(), moment() + timedelta(days=3))
    from gtm.modules.outreach import send_now

    await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=True, now=moment())
    await fresh(db_session, draft)
    assert draft.send_after is None and (await tick(db_session, gmail, moment()))["sent"] == 1


async def test_a_bad_time_or_a_linkedin_step_is_refused_and_nothing_is_approved(db_session):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana", "Quick question")
    with pytest.raises(Unprocessable, match="at least 5 minutes"):
        await actions.approve(db_session, rep, draft.id, moment(), moment() + timedelta(minutes=1))
    await fresh(db_session, draft)
    assert draft.status == "draft"
    (await db_session.get(OutreachDraftRecord, draft.id)).channel = "linkedin_message"
    await db_session.flush()
    with pytest.raises(Unprocessable, match="Send later is for emails"):
        await actions.approve(db_session, rep, draft.id, moment(), moment() + timedelta(days=1))


async def test_every_hold_is_still_checked_when_it_comes_due(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana", "Quick question")
    await actions.approve(db_session, rep, draft.id, moment(), moment() + timedelta(days=1))
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    when = (draft.scheduled_for or moment() + timedelta(days=1)) + timedelta(minutes=1)
    # The account is set aside in the meantime: when it's due, it's held rather than sent.
    person = await db_session.get(ProspectRecord, contact)
    await not_a_fit.mark(db_session, await db_session.get(AccountRecord, person.company_id), "Too small for us", rep.user_id, moment())
    await db_session.flush()
    await tick(db_session, gmail, when)
    await fresh(db_session, draft)
    assert gmail.sent == [] and draft.status in ("held", "approved", "scheduled") and draft.status != "sent"


# Deal-cycle replies


async def test_a_deal_reply_approved_for_later_goes_at_that_time_and_not_before(db_session, monkeypatch):
    ae, sdr, _, deal = await deal_scene(db_session)
    await connected(db_session, sdr)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    gmail = FakeGmail()
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": "Hi Dana", "attachments": []}, NOW)
    later = NOW + timedelta(days=1)
    await drafts.approve(db_session, sdr, draft.id, NOW, later)
    assert draft.status == APPROVED and draft.send_after == later
    assert await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW) == {"sent": 0, "failed": 0} and gmail.sent == []
    assert await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), later + timedelta(minutes=1)) == {"sent": 1, "failed": 0}
    assert draft.status == SENT


async def test_a_deal_reply_can_be_taken_back_before_its_time_and_not_after_it_went(db_session, monkeypatch):
    ae, sdr, _, deal = await deal_scene(db_session)
    await connected(db_session, sdr)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": "Hi Dana", "attachments": []}, NOW)
    # An ordinary approval has no time to cancel.
    await drafts.approve(db_session, sdr, draft.id, NOW)
    with pytest.raises(Conflict):
        await drafts.cancel_send_later(db_session, sdr, draft.id, NOW)
    await drafts.run_sends(db_session, FakeGmail(), FakeWorkspace(), FakeTokens(), NOW)
    other = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Notes", "body": "Hello", "attachments": []}, NOW)
    await drafts.approve(db_session, sdr, other.id, NOW, NOW + timedelta(days=2))
    await drafts.cancel_send_later(db_session, sdr, other.id, NOW)
    assert (other.status, other.send_after, other.approved_at) == (DRAFT, None, None)
    gmail = FakeGmail()
    assert (await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW + timedelta(days=3)))["sent"] == 0
