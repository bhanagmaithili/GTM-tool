"""The legacy leaderboard and scorecard follow the same current-owner rule as the rebuilt Activity tab (Rakesh, 15 Nov 2026)."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from app.api.v1.endpoints import analytics as legacy
from app.services import performance_metrics as pm
from app.services.touch_credit import NOT_COUNTED, owners_of
from gtm.modules.analytics import reach
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.reports import activity_report, mail
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, make_account, make_prospect, make_user


def _period():
    now = utc_now_naive()
    return pm.Period(start=now - timedelta(days=1), end=now + timedelta(days=1), granularity="custom", label="test")


async def _world(db):
    sdr = await make_user(db, role="sdr", name="Dee", email="dee@beacon.li")
    other = await make_user(db, role="sdr", name="Oz", email="oz@beacon.li")
    mine = await make_account(db, name="Mine", domain="mine.example", sdr_id=sdr)
    theirs = await make_account(db, name="Theirs", domain="theirs.example", sdr_id=other)
    orphan = await make_account(db, name="Orphan", domain="orphan.example")
    people = {name: await make_prospect(db, account, first_name=name, email=f"{name.lower()}@x.example") for name, account in (("Mine", mine), ("Theirs", theirs), ("Orphan", orphan))}
    at = utc_now_naive() - timedelta(hours=2)
    for n, (name, contact) in enumerate(people.items()):
        await add_activity(db, type="call", source="manual", created_by_id=sdr, contact_id=contact, call_outcome="connected", created_at=at)
        await add_activity(db, type="linkedin", medium="linkedin", source="manual", created_by_id=sdr, contact_id=contact, content="Connected", created_at=at)
        await add_activity(db, type="email", source="instantly", email_from="dee@beaconli.co", email_message_id=f"m{n}", email_to=f"{name.lower()}@x.example", contact_id=contact, created_at=at)
    await db.commit()
    return sdr, other


async def test_the_scorecard_counts_only_owned_accounts_and_unassigned_holds_the_orphan(db_session):
    sdr, other = await _world(db_session)
    period = _period()
    assert await pm.calls_made(db_session, sdr, period) == 1  # Mine; Theirs is Oz's, Orphan is nobody's
    assert await pm.calls_connected(db_session, sdr, period) == 1
    assert await pm.contacts_dialed(db_session, sdr, period) == 1
    assert await pm.linkedin_touches(db_session, sdr, period) == 1
    assert await pm.emails_sent(db_session, sdr, period) == 1
    assert await pm.calls_made(db_session, other, period) == 0 and await pm.emails_sent(db_session, other, period) == 0  # Oz did nothing
    assert await pm.calls_made(db_session, None, period) == 2  # the team: Mine and the Unassigned Orphan; Theirs is counted for nobody
    assert (await pm.rep_activity_counts(db_session, period, [sdr]))[sdr] == {"calls_made": 1, "calls_connected": 1, "linkedin_touches": 1}


async def test_the_legacy_numbers_are_the_rebuilt_activity_tab_numbers(db_session):
    sdr, _other = await _world(db_session)
    period = _period()
    got = await reach.load(db_session, period.start, period.end, await load_stages(db_session))
    work = got.by_rep[sdr]
    assert (await pm.calls_made(db_session, sdr, period), await pm.linkedin_touches(db_session, sdr, period)) == (work.calls, work.linkedin)
    assert await pm.emails_sent(db_session, sdr, period) == work.emails == (await mail.counts(db_session, period.start, period.end))[sdr].sent
    unassigned = got.by_rep[None]
    assert (await pm.calls_made(db_session, None, period)) == work.calls + unassigned.calls
    counted = await activity_report.touches(db_session, period.start, period.end, ("linkedin",))
    assert await pm.linkedin_touches(db_session, sdr, period) == counted[(sdr, "linkedin")]


async def test_the_legacy_leaderboard_rule_drops_other_owners_and_keeps_unassigned(db_session):
    sdr, other = await _world(db_session)
    owners = await owners_of(db_session)
    from sqlalchemy import select

    from app.models.contact import Contact

    ids = {row.first_name: row.id for row in (await db_session.execute(select(Contact.id, Contact.first_name))).all()}

    def row(name):
        return SimpleNamespace(source="manual", medium="call", type="call", event_metadata={}, created_by_id=sdr, contact_id=ids[name], deal_id=None)

    rep = lambda name: legacy._activity_rep_id(row(name), deal_owner={}, contact_owner={}, rep_id_by_local=None, owners=owners)  # noqa: E731
    assert rep("Mine") == sdr
    assert rep("Theirs") == NOT_COUNTED and not legacy._is_rep(rep("Theirs"), {sdr, other})
    assert rep("Orphan") is None and legacy._is_rep(None, {sdr, other})  # Unassigned stays a bucket
