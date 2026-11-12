"""A campaign's People tab says why someone hasn't started (12 Nov 2026): Waiting for room only means room there too.
The reason is Review & send's (outreach.waiting.one_reason), looked up for the queued people on the page only."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import holds
from gtm.modules.outreach.schemas import PauseBody
from gtm.modules.sequences import enroll, views
from gtm.modules.sequences.manage import _store
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import EnrollIn
from tests.gtm.test_gtm_outreach import admin_actor, company_for, email_step, now, person, rep_actor, sequence_with


async def _campaign(session, queued: list[tuple[str, str]]):
    """A rep with room for two a day, two people started and one more waiting per (first name, account) given. Returns the rep, the campaign and each account's id by name."""
    rep = await rep_actor(session, inboxes=1)
    await _store(session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 2}})
    campaign = await sequence_with(session, rep, [email_step()], name="Beacon 19-day")
    accounts = {name: await company_for(session, rep, name) for name in {"Acme", *(account for _first, account in queued)}}
    started = [await person(session, rep, accounts["Acme"], first) for first in ("Ann", "Bo")]
    waiting = [await person(session, rep, accounts[account], first) for first, account in queued]
    result = await enroll.enroll(session, rep, campaign, EnrollIn(prospect_ids=started))
    assert result.enrolled == 2
    result = await enroll.enroll(session, rep, campaign, EnrollIn(prospect_ids=waiting))
    assert result.queued == len(queued), result
    return rep, campaign, accounts


def _shown(page) -> dict[str, tuple[str, str, str | None]]:
    return {row.prospect.name: (row.status, row.status_label, row.waiting_note) for row in page.items}


async def test_someone_waiting_only_for_room_reads_waiting_for_room_with_no_note(db_session):
    rep, campaign, _ = await _campaign(db_session, [("Cy", "Acme")])
    shown = _shown(await views.people(db_session, rep, campaign, None, None))
    assert shown["Cy Lee"] == ("queued", "Waiting for room", None)
    # Someone already started never carries a waiting note.
    assert shown["Ann Lee"] == ("active", "In progress", None)


async def test_a_not_a_fit_account_is_the_reason_not_room(db_session):
    rep, campaign, accounts = await _campaign(db_session, [("Cy", "Acme"), ("Di", "Parked")])
    await not_a_fit.mark(db_session, await db_session.get(AccountRecord, accounts["Parked"]), "Too small for us", rep.user_id, now())
    await db_session.flush()
    shown = _shown(await views.people(db_session, rep, campaign, None, None))
    assert shown["Di Lee"] == ("queued", "Waiting for room", "Parked is marked Not a fit.")
    assert shown["Cy Lee"][2] is None


async def test_an_account_on_hold_is_the_reason_and_says_who_resumes_it(db_session):
    rep, campaign, accounts = await _campaign(db_session, [("Cy", "Acme"), ("Di", "Held")])
    await holds.place(db_session, rep, accounts["Held"], PauseBody(reason="other", comment="Holding it for the quarter."), now(), review="approved", batch_id=uuid.uuid4())
    await db_session.flush()
    shown = _shown(await views.people(db_session, rep, campaign, None, None))
    assert shown["Di Lee"][2] == "Held is on hold for you: Other. Resume it on Review & send to add people."
    assert shown["Cy Lee"][2] is None
    # Someone else reading the tab isn't told it's on hold "for you".
    admin = await admin_actor(db_session)
    assert _shown(await views.people(db_session, admin, campaign, None, None))["Di Lee"][2] == "Held is on hold: Other. The rep who put it on hold, or an admin, resumes it."


async def test_a_start_date_still_to_come_is_the_reason(db_session):
    rep, campaign, _ = await _campaign(db_session, [("Cy", "Acme"), ("Di", "Acme")])
    later = now() + timedelta(days=3)
    di = await db_session.scalar(select(EnrollmentRecord).join(views.ProspectRecord, views.ProspectRecord.id == EnrollmentRecord.contact_id).where(views.ProspectRecord.first_name == "Di"))
    di.start_after = later
    await db_session.flush()
    shown = _shown(await views.people(db_session, rep, campaign, None, None))
    assert shown["Di Lee"][2] == f"Starts on {later:%d %b}." and shown["Cy Lee"][2] is None
    # Once the date has passed, room is all they wait for.
    di.start_after = now() - timedelta(days=1)
    await db_session.flush()
    assert _shown(await views.people(db_session, rep, campaign, None, None))["Di Lee"][2] is None


async def test_a_campaign_that_isnt_live_is_the_reason_for_everyone_waiting(db_session):
    rep, campaign, _ = await _campaign(db_session, [("Cy", "Acme"), ("Di", "Acme")])
    await db_session.execute(text("UPDATE sequences SET status = 'paused' WHERE id = :id"), {"id": campaign})
    db_session.expire_all()
    shown = _shown(await views.people(db_session, rep, campaign, None, None))
    assert shown["Cy Lee"][2] == shown["Di Lee"][2] == "The campaign Beacon 19-day isn't live, so nobody starts in it until it's set live."
    assert shown["Ann Lee"][2] is None


async def test_pages_counts_and_the_state_filter_still_work_with_the_reasons(db_session):
    rep, campaign, accounts = await _campaign(db_session, [("Cy", "Acme"), ("Di", "Parked"), ("Ed", "Parked")])
    await not_a_fit.mark(db_session, await db_session.get(AccountRecord, accounts["Parked"]), "Too small for us", rep.user_id, now())
    await db_session.flush()
    waiting = await views.people(db_session, rep, campaign, "queued", None)
    assert waiting.total == 3 and (waiting.counts.queued, waiting.counts.active) == (3, 2)
    assert sorted(note or "" for _s, _l, note in _shown(waiting).values()) == ["", "Parked is marked Not a fit.", "Parked is marked Not a fit."]
    # A page carries the reason of the people on it, and the total stays everyone's.
    seen: dict[str, tuple[str, str, str | None]] = {}
    for offset in range(5):
        one = await views.people(db_session, rep, campaign, None, None, limit=1, offset=offset)
        assert one.total == 5 and len(one.items) == 1
        seen.update(_shown(one))
    assert {name: note for name, (_s, _l, note) in seen.items()} == {"Ann Lee": None, "Bo Lee": None, "Cy Lee": None, "Di Lee": "Parked is marked Not a fit.", "Ed Lee": "Parked is marked Not a fit."}
    assert _shown(await views.people(db_session, rep, campaign, "active", None)).keys() == {"Ann Lee", "Bo Lee"}
