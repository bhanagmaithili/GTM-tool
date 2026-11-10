"""Tomorrow's Account Meetings in Chat (Treelife, 10 Nov): only a real prospect account, matched by an attendee's domain, with its own AE."""
from __future__ import annotations

import uuid
from datetime import date
from types import SimpleNamespace

from sqlalchemy import select, text

from app.models.settings import WorkspaceSettings
from app.tasks import ae_meeting_reminder as post
from gtm.modules.dealcycle import store
from gtm.platform.identity import UserRecord
from tests.gtm.factories import make_account, make_user

VENDORS = frozenset({"treelife.com"})


def _company(**kw):
    base = dict(name="Acme", domain="acme.com", additional_domains=None, account_status="meeting_booked", assigned_to_id=uuid.uuid4(), sdr_id=None, sourcing_batch_id=uuid.uuid4())
    return SimpleNamespace(**{**base, **kw})


def _verdict(emails, *, company, how="domain", stage=None, vendors=VENDORS):
    has_outside, domains, vendor_seen = post._outside_domains(emails, vendors)
    return post._decide(has_outside=has_outside, vendor_seen=vendor_seen, domains=domains, company=company, how=how, deal_stage=stage, vendors=vendors)


def test_a_prospect_account_with_no_deal_or_a_demo_scheduled_deal_is_posted_with_its_reason():
    assert _verdict(["rep@beacon.li", "cto@acme.com"], company=_company()) == (True, "prospect account with no deal yet")
    assert _verdict(["rep@beacon.li", "cto@acme.com"], company=_company(), stage="demo_scheduled") == (True, "deal at demo_scheduled")
    ok, why = _verdict(["rep@beacon.li", "cto@acme.com"], company=_company(), stage="demo_done")
    assert not ok and "demo_done" in why


def test_a_vendor_company_with_no_deal_is_never_posted_even_when_it_is_in_the_crm():
    treelife = _company(name="Treelife", domain="treelife.com", assigned_to_id=None, sourcing_batch_id=None, account_status=None)
    ok, why = _verdict(["john@beacon.li", "lawyer@treelife.com"], company=treelife)
    assert not ok and "vendor or advisor attendees" in why
    # Even if the attendee list somehow named the company by its other domain, the account's own domain on the list stops it.
    ok, why = _verdict(["john@beacon.li", "x@other.com"], company=_company(name="Treelife", domain="treelife.com"))
    assert not ok and "vendor and advisor list" in why


def test_a_vendor_next_to_a_customer_does_not_hide_the_customer_or_make_it_multi_party():
    assert _verdict(["a@beacon.li", "cfo@zellis.com", "counsel@treelife.com"], company=_company(name="Zellis", domain="zellis.com"))[0] is True


def test_a_multi_party_event_and_an_internal_only_meeting_are_not_account_meetings():
    ok, why = _verdict(["a@beacon.li", "x@one.com", "y@two.com", "z@three.com"], company=_company())
    assert not ok and "multi-party" in why
    ok, why = _verdict(["a@beacon.li", "b@beacon.li", "c@beaconli.co"], company=None)
    assert not ok and "internal only" in why


def test_a_company_found_only_by_the_event_title_is_not_posted():
    ok, why = _verdict(["a@beacon.li", "someone@elsewhere.com"], company=_company(name="Notion"), how="title")
    assert not ok and "title only" in why


def test_an_account_nobody_has_worked_or_that_is_parked_is_not_a_prospect():
    assert not _verdict(["a@beacon.li", "x@acme.com"], company=_company(account_status="not_a_fit"))[0]
    assert not _verdict(["a@beacon.li", "x@acme.com"], company=_company(account_status="dnd"))[0]
    nobody = _company(account_status=None, assigned_to_id=None, sdr_id=None, sourcing_batch_id=None)
    assert not _verdict(["a@beacon.li", "x@acme.com"], company=nobody)[0]
    assert _verdict(["a@beacon.li", "x@acme.com"], company=_company(account_status=None, assigned_to_id=None))[0]  # came from a sourcing list


async def test_the_ae_is_the_owner_never_the_attendee_and_no_owner_tells_john(db_session):
    ae = await make_user(db_session, role="ae", name="Pravalika Rao")
    john = await make_user(db_session, role="sales_head", name="John Doe")
    (await store.settings_of(db_session)).john_email = (await db_session.scalar(select(UserRecord.email).where(UserRecord.id == john))).lower()
    await db_session.commit()

    assert await post._get_ae_name(db_session, ae) == "Pravalika"
    assert await post._get_ae_name(db_session, None) is None  # no fallback to the first Beacon attendee

    account = await make_account(db_session, name="Ownerless")
    day = date(2026, 11, 11)
    await post._tell_john_no_owner(db_session, [(account, "Ownerless", day)])
    await post._tell_john_no_owner(db_session, [(account, "Ownerless", day)])  # asked twice, told once
    bells = (await db_session.execute(text("SELECT title FROM notifications WHERE user_id = :u AND type = 'meeting_no_ae'"), {"u": john})).all()
    assert len(bells) == 1 and "Ownerless" in bells[0][0]


async def test_the_vendor_list_is_read_from_settings_without_noise(db_session):
    row = (await db_session.execute(select(WorkspaceSettings).where(WorkspaceSettings.id == 1))).scalar_one_or_none()
    if row is None:
        row = WorkspaceSettings(id=1)
        db_session.add(row)
    row.vendor_domains = ["Treelife.com", " www.counsel.io ", ""]
    await db_session.commit()
    assert await post._vendor_domains(db_session) == frozenset({"treelife.com", "counsel.io"})
