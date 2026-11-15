"""Account Backlog: an account leaves Unassigned only with an AE and an SDR, and the SDR suggested goes by where the prospects are (Annie, 5 Nov)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text

from app.tasks.sourcing import sync_assignments
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing import backlog
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.auth import Actor
from gtm.platform.identity import UserPermissionRecord
from tests.gtm.factories import make_account, make_prospect, make_user

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 6, 17, 0)
TODAY = NOW.date()
SALES = {"sales", "partner"}


def row(domain: str, *, section: str = "sales", motion: str = "M1", status: str = "approved", **columns: Any) -> SourcingAccountRecord:
    values = {"company_name": domain.split(".")[0].title(), "research": {}, "research_history": [], "routing_notes": [], "review_loop_state": "none", "backlog_at": NOW - timedelta(days=3), **columns}
    return SourcingAccountRecord(section=section, motion=motion, domain=domain, status=status, **values)


def annie_as(user_id) -> Actor:
    return Actor(user_id=user_id, role="sdr", name="Annie", email="annie@beacon.test")


async def listed(session, view: str):
    rows, total = await backlog.list_backlog(session, "sales", view, "company", None, 50, 0, TODAY)
    return {item.company_name: item for item in rows}, total


async def test_an_account_with_an_ae_stays_in_unassigned_until_it_has_an_sdr_too(db_session):
    ae, sdr, annie = await make_user(db_session, role="ae", name="Ada AE"), await make_user(db_session, role="sdr", name="Sam SDR"), await make_user(db_session, role="sdr", name="Annie")
    kept, other = row("acme.com"), row("beta.com", status="backlog")
    db_session.add_all([kept, other])
    await db_session.flush()

    kept_id = kept.id
    await backlog.assign(db_session, annie_as(annie), SALES, [kept_id], ae, NOW)

    # The AE is chosen and shown, and the account is still listed as waiting for its SDR.
    shown, total = await listed(db_session, "unassigned")
    assert total == 2 and (shown["Acme"].assigned_ae.name, shown["Acme"].assigned_sdr, shown["Acme"].suggested_ae) == ("Ada AE", None, None)
    assert shown["Acme"].suggested_sdr is not None  # still to choose
    overview = await backlog.overview(db_session, "sales", TODAY)
    assert (overview.unassigned, overview.assigned) == (2, 0)
    # The AE is written and told at once, without waiting for the SDR.
    company = kept.company_id
    assert await sync_assignments(db_session) == 1
    db_session.expire_all()
    assert (await db_session.get(AccountRecord, company)).assigned_to_id == ae
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE user_id = :u AND type = 'sourcing_assigned'"), {"u": ae}) == 1
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE recommended_action IS NOT NULL AND assigned_to_id = :u"), {"u": ae}) >= 1  # its campaign task

    await backlog.assign_sdr(db_session, SALES, [kept_id], sdr, NOW)

    await db_session.refresh(kept)
    assert kept.status == "assigned"
    overview = await backlog.overview(db_session, "sales", TODAY)
    assert (overview.unassigned, overview.assigned) == (1, 1)
    assert list((await listed(db_session, "assigned"))[0]) == ["Acme"]


async def test_an_sdr_chosen_first_waits_for_the_ae(db_session):
    ae, sdr, annie = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr", name="Sam SDR"), await make_user(db_session, role="sdr", name="Annie")
    first = row("acme.com")
    db_session.add(first)
    await db_session.flush()

    await backlog.assign_sdr(db_session, SALES, [first.id], sdr, NOW)
    assert (first.status, first.assigned_sdr_id) == ("approved", sdr)
    shown, _ = await listed(db_session, "unassigned")
    assert (shown["Acme"].assigned_sdr.name, shown["Acme"].assigned_ae, shown["Acme"].suggested_sdr) == ("Sam SDR", None, None)

    await backlog.assign(db_session, annie_as(annie), SALES, [first.id], ae, NOW)

    assert (first.status, first.assigned_ae_id, first.assigned_sdr_id) == ("assigned", ae, sdr)


async def test_a_snoozed_account_assigned_an_ae_comes_back_to_unassigned_and_a_partner_account_needs_a_partnerships_sdr_first(db_session):
    ae, annie = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr", name="Annie")
    partner_ae = await make_user(db_session, role="ae")
    db_session.add(UserPermissionRecord(user_id=partner_ae, capability="partner_workspace", allowed=True))
    snoozed = row("acme.com", status="snoozed", snoozed_until=date(2026, 12, 1))
    partner = row("pshop.com", section="partner", motion="M3")
    db_session.add_all([snoozed, partner])
    await db_session.flush()

    await backlog.assign(db_session, annie_as(annie), SALES, [snoozed.id], ae, NOW)
    held = await backlog.assign(db_session, annie_as(annie), SALES, [partner.id], partner_ae, NOW)

    assert (snoozed.status, snoozed.snoozed_until, snoozed.assigned_ae_id) == ("backlog", None, ae)
    # A partner account leaves the backlog with an SDR too (14 Nov): with none on the row or in Settings it stays, and says why.
    assert held.changed == 0 and "SDR" in held.skipped[0]["reason"] and (partner.status, partner.assigned_ae_id) != ("assigned", partner_ae)
    partner_sdr = await make_user(db_session, role="sdr", name="Pat")
    db_session.add(UserPermissionRecord(user_id=partner_sdr, capability="partner_workspace", allowed=True))
    await db_session.flush()
    assert (await backlog.assign_sdr(db_session, SALES, [partner.id], annie, NOW)).changed == 0  # Annie isn't on the partnerships team: not a partner SDR
    assert (await backlog.assign_sdr(db_session, SALES, [partner.id], partner_sdr, NOW)).changed == 1
    await backlog.assign(db_session, annie_as(annie), SALES, [partner.id], partner_ae, NOW)
    assert (partner.status, partner.assigned_ae_id) == ("assigned", partner_ae)


async def test_an_account_with_an_ae_leaves_the_needs_an_owner_and_thin_panels_and_cant_be_snoozed_or_dismissed(db_session):
    ae, annie = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr", name="Annie")
    hot, quiet = row("hot.com", high_intent=True), row("quiet.com", high_intent=True)
    db_session.add_all([hot, quiet])
    await db_session.flush()
    assert {item.company_name for item in await backlog.action_items(db_session, "sales", TODAY)} == {"Hot", "Quiet"}

    await backlog.assign(db_session, annie_as(annie), SALES, [hot.id], ae, NOW)

    assert [item.company_name for item in await backlog.action_items(db_session, "sales", TODAY)] == ["Quiet"]
    snoozed = await backlog.snooze(db_session, SALES, [hot.id], date(2026, 12, 1), TODAY, NOW)
    dismissed = await backlog.dismiss(db_session, SALES, [hot.id], "No", NOW)
    note = {"company": "Hot", "reason": "It has an AE: pick its SDR to finish assigning it"}
    assert (snoozed.changed, snoozed.skipped, dismissed.changed, dismissed.skipped) == (0, [note], 0, [note])


async def sdrs(session) -> dict[str, Any]:
    """The four SDRs Annie names: the international one by his email, and the others. A seeded database has them already."""
    found = {}
    for name, email in (("Dyuthith Din", "dyuthith@beacon.li"), ("Jacob David Raudy", "jacob@beacon.li"), ("Mahesh Pothula", "mahesh@beacon.li"), ("Will Schreiner", "will@beacon.li")):
        who = await session.scalar(text("SELECT id FROM users WHERE email = :email"), {"email": email})
        if who is None:
            who = await make_user(session, role="sdr", name=name, email=email)
        await session.execute(text("UPDATE users SET role = 'sdr', is_active = true, takes_new_accounts = true, name = :name WHERE id = :id"), {"id": who, "name": name})
        found[name.split()[0]] = who
    # Nobody else is a candidate, so the turns are the three and the international one's alone.
    await session.execute(text("UPDATE users SET is_active = false WHERE role = 'sdr' AND id <> ALL(:keep)"), {"keep": list(found.values())})
    return found


async def prospects(session, account, *places: str, phone: str | None = None):
    for index, place in enumerate(places):
        await make_prospect(session, account, first_name=f"P{index}", last_name="X", enrichment_data={"prospecting": {"location": place}} if place else None, phone=phone)


async def suggested_sdr(session, account_name: str) -> str | None:
    shown, _ = await listed(session, "unassigned")
    return shown[account_name].suggested_sdr.name if shown[account_name].suggested_sdr else None


async def test_the_suggested_sdr_is_the_international_one_when_most_known_prospects_are_outside_the_us(db_session):
    await sdrs(db_session)
    mostly_abroad = await make_account(db_session, name="Abroad", domain="abroad.com")
    mostly_us = await make_account(db_session, name="Domestic", domain="domestic.com")
    half = await make_account(db_session, name="Half", domain="half.com")
    unknown = await make_account(db_session, name="Unknown", domain="unknown.com")
    await prospects(db_session, mostly_abroad, "London, United Kingdom", "Bengaluru, India", "Austin, TX", "")  # 2 of 3 known are outside; one unknown is left out
    await prospects(db_session, mostly_us, "Austin, TX", "United States", "USA", "Berlin, Germany")
    await prospects(db_session, half, "Austin, TX", "Paris, France")  # exactly half
    await prospects(db_session, unknown, "", "")
    for domain, company in (("abroad.com", mostly_abroad), ("domestic.com", mostly_us), ("half.com", half), ("unknown.com", unknown)):
        db_session.add(row(domain, company_id=company))
    await db_session.flush()

    assert await suggested_sdr(db_session, "Abroad") == "Dyuthith Din"
    for name in ("Domestic", "Half", "Unknown"):
        assert await suggested_sdr(db_session, name) in {"Jacob David Raudy", "Mahesh Pothula", "Will Schreiner"}, name


async def test_a_phone_number_with_a_country_code_counts_and_unknown_is_left_out(db_session):
    await sdrs(db_session)
    account = await make_account(db_session, name="Callers", domain="callers.com")
    await prospects(db_session, account, "", phone="+44 20 7946 0958")  # a UK number says where they are
    await prospects(db_session, account, "", "", phone="12345")  # no country code: unknown
    db_session.add(row("callers.com", company_id=account))
    await db_session.flush()

    assert await suggested_sdr(db_session, "Callers") == "Dyuthith Din"  # 1 known, 1 outside


async def test_the_others_take_turns_and_an_account_that_has_an_sdr_keeps_them(db_session):
    people = await sdrs(db_session)
    for index in range(6):
        db_session.add(row(f"co{index}.com", company_name=f"Co{index}", backlog_at=NOW - timedelta(days=index + 1)))
    kept = await make_account(db_session, name="Kept", domain="kept.com", sdr_id=people["Will"])
    db_session.add(row("kept.com", company_id=kept))
    await db_session.flush()

    shown, _ = await listed(db_session, "unassigned")
    turns = [shown[f"Co{index}"].suggested_sdr.name for index in range(6)]
    assert "Dyuthith Din" not in turns and sorted(set(turns)) == ["Jacob David Raudy", "Mahesh Pothula", "Will Schreiner"]
    assert {turns.count(name) for name in set(turns)} <= {1, 2, 3}  # shared out, not all to one
    assert shown["Kept"].suggested_sdr.name == "Will Schreiner"  # its own SDR, as before
    # Signals' suggestion is unchanged: the rule is the backlog's.
    stray = await select_signals_sdr(db_session)
    assert stray is not None


async def select_signals_sdr(session):
    from gtm.modules.sourcing import owner_suggestions

    suggester = await owner_suggestions.suggester(session, [])
    return suggester.sdr_for(None, None)
