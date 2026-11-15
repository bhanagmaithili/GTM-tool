"""A touch counts only for an owner of its account as it is now: the account's AE or SDR (Sales), its partner AE or SDR (Partnerships) (Rakesh, 15 Nov 2026)."""
from __future__ import annotations

from datetime import timedelta

from gtm.modules.analytics import reach
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.reports import activity_report, calls, mail
from gtm.modules.accounts import touch_owners
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, insert_row, make_account, make_prospect, make_user


async def _world(db):
    sdr = await make_user(db, role="sdr", name="Dee")
    other = await make_user(db, role="sdr", name="Oz")
    ae = await make_user(db, role="ae", name="Ann")
    mine = await make_account(db, name="Mine", domain="mine.example", sdr_id=sdr, assigned_to_id=ae)
    theirs = await make_account(db, name="Theirs", domain="theirs.example", sdr_id=other, assigned_to_id=ae)
    orphan = await make_account(db, name="Orphan", domain="orphan.example")
    people = {name: await make_prospect(db, account, first_name=name, email=f"{name.lower()}@x.example") for name, account in (("Mine", mine), ("Theirs", theirs), ("Orphan", orphan))}
    stray = await make_prospect(db, None, first_name="Stray", email="stray@x.example")
    at = utc_now_naive() - timedelta(hours=2)
    for contact in (*people.values(), stray):
        await add_activity(db, type="call", source="manual", created_by_id=sdr, contact_id=contact, call_outcome="connected", created_at=at)
        await add_activity(db, type="linkedin", medium="linkedin", source="manual", created_by_id=sdr, contact_id=contact, content="Connected", created_at=at)
    await db.commit()
    return sdr, other, ae, people


def _span():
    now = utc_now_naive()
    return now - timedelta(days=1), now + timedelta(days=1)


async def test_the_rule_for_each_kind_of_account(db_session):
    sdr, other, ae, people = await _world(db_session)
    owners = await touch_owners.touch_owners(db_session)
    mine, theirs, orphan, stray = people["Mine"], people["Theirs"], people["Orphan"], None
    assert owners.credit(sdr, mine, None).rep == sdr and owners.credit(sdr, mine, None).why == "Account's SDR"
    assert owners.credit(ae, mine, None).why == "Account's AE"
    not_theirs = owners.credit(sdr, theirs, None)
    assert not not_theirs.counts and "Oz" in not_theirs.why  # somebody else owns it: nobody's
    nobody = owners.credit(sdr, orphan, None)
    assert nobody.counts and nobody.rep is None and nobody.why == "Nobody owns the account"
    no_account = owners.credit(sdr, stray, None)
    assert no_account.counts and no_account.rep is None and no_account.why == "No account on the person"


async def test_calls_and_linkedin_count_on_owned_accounts_and_unassigned_shows_the_rest(db_session):
    sdr, _other, _ae, _people = await _world(db_session)
    start, end = _span()
    done = await calls.load(db_session, start, end)
    assert sorted((c.rep_id == sdr, c.why) for c in done) == sorted([(True, "Account's SDR"), (False, "Nobody owns the account"), (False, "No account on the person")])
    counted = await activity_report.touches(db_session, start, end, ("linkedin",))
    assert counted[(sdr, "linkedin")] == 1 and counted[(None, "linkedin")] == 2  # Theirs is nobody's; Orphan and the stray person are Unassigned


async def test_the_lists_are_the_counts(db_session):
    sdr, _other, _ae, _people = await _world(db_session)
    start, end = _span()
    owners = await touch_owners.touch_owners(db_session)
    counted = await activity_report.touches(db_session, start, end, ("linkedin",), owners)
    rows = await activity_report.touch_rows(db_session, start, end, sdr, ("linkedin",), owners)
    assert len(rows) == counted[(sdr, "linkedin")] == 1 and rows[0].why == "Account's SDR" and "Dee" in rows[0].account_owner
    unassigned = await activity_report.touch_rows(db_session, start, end, None, ("linkedin",), owners)
    assert len(unassigned) == counted[(None, "linkedin")] == 2
    got = await reach.load(db_session, start, end, await load_stages(db_session), keep=sdr)
    work = got.by_rep[sdr]
    assert (work.calls, work.linkedin) == (1, 1) and {e.why for e in work.events} == {"Account's SDR"} and len(work.events) == 2
    assert got.by_rep[None].calls == 2  # Unassigned


async def test_email_counts_follow_the_account_owner(db_session):
    sdr = await make_user(db_session, role="sdr", name="Dee", email="dee@beacon.li")
    other = await make_user(db_session, role="sdr", name="Oz", email="oz@beacon.li")
    mine = await make_account(db_session, name="Mine", domain="mine.example", sdr_id=sdr)
    theirs = await make_account(db_session, name="Theirs", domain="theirs.example", sdr_id=other)
    a, b = await make_prospect(db_session, mine, email="a@mine.example"), await make_prospect(db_session, theirs, email="b@theirs.example")
    at = utc_now_naive() - timedelta(hours=1)
    for n, (contact, to) in enumerate(((a, "a@mine.example"), (b, "b@theirs.example"))):
        await add_activity(db_session, type="email", source="instantly", email_from="dee@beaconli.co", email_message_id=f"m{n}", email_to=to, contact_id=contact, created_at=at)
    await db_session.commit()
    start, end = _span()
    got = await mail.counts(db_session, start, end)
    assert got[sdr].sent == 1 and other not in got and sum(c.sent for c in got.values()) == 1


async def test_a_partner_account_counts_for_its_partner_owner_in_partnerships_and_not_in_sales(db_session):
    partner_ae = await make_user(db_session, role="partner", name="Pia")
    account = await make_account(db_session, name="Movate", domain="movate.example")
    person = await make_prospect(db_session, account, email="p@movate.example")
    await insert_row(db_session, "company_workspace", company_id=account, workspace="partner", ae_id=partner_ae, sdr_id=None)
    await add_activity(db_session, type="linkedin", medium="linkedin", source="manual", created_by_id=partner_ae, contact_id=person, content="Hi", created_at=utc_now_naive() - timedelta(hours=1))
    await db_session.commit()
    start, end = _span()
    assert (await activity_report.touches(db_session, start, end, ("linkedin",))) == {}  # a partner-only account is not a Sales account
    workspace.scope(db_session, workspace.PARTNER)
    counted = await activity_report.touches(db_session, start, end, ("linkedin",))
    assert counted[(partner_ae, "linkedin")] == 1
