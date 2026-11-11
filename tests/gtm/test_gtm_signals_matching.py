"""Signals reach the owners of the account they name: matched by domain, then name (P0, 4 Nov).

Before, a Sales Navigator signal matched only a known prospect or a watched company, so owned accounts' signals sat in Unmatched.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, text, update

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch.models import EngageItemRecord
from gtm.modules.watchtower import config, signals, triage
from gtm.modules.watchtower.schemas import IncomingSignal, SignalsBody
from gtm.tools import rematch_unmatched_signals as rematch
from tests.gtm.factories import make_account, make_user

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 4, 12, 0)


@pytest.fixture(autouse=True)
def the_tools_clock(monkeypatch):
    """The tools and the tick under test read the real clock for "in the last 7 days"; these tests' signals were captured at NOW, so the clock they read is NOW."""
    monkeypatch.setattr("gtm.platform.types.utc_now_naive", lambda: NOW)
    monkeypatch.setattr(rematch, "utc_now_naive", lambda: NOW)


def alert(**fields: Any) -> IncomingSignal:
    return IncomingSignal(**{"type": "post", "key": "a1", "person": "Jane Doe", "person_url": "https://www.linkedin.com/in/jane-doe", "company": "Acme", "detail": "Our go-live backlog", "captured_at": "2026-11-04T10:00:00Z", **fields})


async def sent(session, *items: IncomingSignal):
    rep = await make_user(session, role="ae", name="Zoe Capture")  # last by name, so never the suggested AE
    await config.config_for(session, rep, None, NOW, seen=True)
    return await signals.take_in(session, rep, SignalsBody(run_id="run-1", signals=list(items)), "watchtower/0.2.0", NOW)


async def one(session) -> IntentSignalRecord:
    return await session.scalar(select(IntentSignalRecord).execution_options(populate_existing=True))


async def items_for(session, user) -> int:
    return int(await session.scalar(select(func.count()).select_from(EngageItemRecord).where(EngageItemRecord.user_id == user)) or 0)


async def bells(session, user) -> int:
    return int(await session.scalar(text("SELECT count(*) FROM notifications WHERE user_id = :u AND type = 'signal_nudge'"), {"u": user}) or 0)


async def test_a_signal_at_an_owned_account_goes_to_its_ae_and_sdr_by_name(db_session):
    ae, sdr = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Acme Inc", domain="acme.com", assigned_to_id=ae, sdr_id=sdr)

    result = await sent(db_session, alert())

    signal = await one(db_session)
    assert (signal.triage, signal.company_id, signal.domain, result.unmatched) == (None, account, "acme.com", 0)
    assert await items_for(db_session, ae) == 1 and await items_for(db_session, sdr) == 1


async def test_the_domain_wins_over_the_name(db_session):
    ae = await make_user(db_session, role="ae")
    by_domain = await make_account(db_session, name="Acme Holdings", domain="acme.io", assigned_to_id=ae)
    await make_account(db_session, name="Acme", domain="other.com", assigned_to_id=ae)

    await sent(db_session, alert(company_url="https://www.acme.io/about"))

    assert (await one(db_session)).company_id == by_domain


async def test_two_accounts_with_the_same_name_match_neither(db_session):
    ae = await make_user(db_session, role="ae")
    await make_account(db_session, name="Acme", domain="acme.com", assigned_to_id=ae)
    await make_account(db_session, name="ACME, Inc.", domain="acme.co.uk", assigned_to_id=ae)

    await sent(db_session, alert())

    signal = await one(db_session)
    assert (signal.triage, signal.company_id) == ("unmatched", None)


async def test_an_account_nobody_owns_waits_with_its_account_and_suggested_owners(db_session):
    ae, sdr = await make_user(db_session, role="ae", name="Pravalika"), await make_user(db_session, role="sdr", name="Sandeep")
    await make_account(db_session, name="Paired", domain="paired.com", assigned_to_id=ae, sdr_id=sdr)
    account = await make_account(db_session, name="Acme", domain="acme.com")

    await sent(db_session, alert())

    page = await triage.listed(db_session, "unmatched", 50, 0, NOW)
    [row] = page.items
    assert (row.company_id, row.account_name, row.ae, row.sdr) == (account, "Acme", None, None)
    assert (row.suggested_ae.name, row.suggested_sdr.name) == ("Pravalika", "Sandeep")  # the SDR that AE works with


async def test_the_rematch_tool_counts_then_moves_only_when_applied(db_session):
    ae, sdr = await make_user(db_session, role="ae", name="Bhavya"), await make_user(db_session, role="sdr")
    owned = await make_account(db_session, name="Owned", domain="owned.com", assigned_to_id=ae, sdr_id=sdr)
    await make_account(db_session, name="Nobody", domain="nobody.com")
    await sent(db_session, alert(key="o", company="Owned"), alert(key="n", company="Nobody"), alert(key="x", company="Stranger"))
    # These came in before the rule: all three wait in Unmatched.
    await db_session.execute(update(IntentSignalRecord).values(triage="unmatched", company_id=None, domain=None))
    old = await db_session.scalar(select(IntentSignalRecord).where(IntentSignalRecord.signal_key == "o"))
    old.captured_at = NOW - timedelta(days=20)
    await db_session.execute(text("DELETE FROM engage_item"))
    await db_session.commit()

    _, lines = await rematch.run(db_session, apply_it=False)
    assert "  to owners: 1" in lines and "  no owner: 1" in lines and "  not in the CRM: 1" in lines
    assert "    Bhavya: 1" in lines and "    Nobody: 1 signal (by name only)" in lines
    assert await db_session.scalar(select(func.count()).select_from(IntentSignalRecord).where(IntentSignalRecord.triage == "unmatched")) == 3

    await rematch.run(db_session, apply_it=True)

    by_key = {row.signal_key: row for row in (await db_session.scalars(select(IntentSignalRecord).execution_options(populate_existing=True))).all()}
    assert (by_key["o"].triage, by_key["o"].company_id) == (None, owned)
    assert by_key["n"].triage == "unmatched" and by_key["n"].company_id is not None
    assert (by_key["x"].triage, by_key["x"].company_id) == ("unmatched", None)
    assert await items_for(db_session, ae) == 0  # 20 days old: on the timeline, not a fresh item


async def nudge_tasks(session, account) -> list:
    return list((await session.execute(text("SELECT title, status, assigned_to_id, source FROM tasks WHERE entity_id = :id AND system_key LIKE 'signal:%' ORDER BY created_at, status"), {"id": account})).all())


async def test_a_matched_signal_nudges_the_owners_in_my_day_once_while_open(db_session):
    ae, sdr = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Acme", domain="acme.com", assigned_to_id=ae, sdr_id=sdr)

    await sent(db_session, alert(type="job_change"), alert(key="a2", person="Raj", person_url="https://www.linkedin.com/in/raj"), alert(key="a3", type="profile_view", person="Lee", person_url="https://www.linkedin.com/in/lee"))

    [task] = await nudge_tasks(db_session, account)
    assert (task.status, task.assigned_to_id, task.source) == ("open", ae, "signals")  # an account's task is in My day for its AE and SDR
    assert task.title == "Jane Doe at Acme started a new role. Reach out while it's fresh."

    await db_session.execute(text("UPDATE tasks SET status = 'completed' WHERE entity_id = :id"), {"id": account})
    await sent(db_session, alert(key="a4", person="Kim", person_url="https://www.linkedin.com/in/kim"))
    assert [row.status for row in await nudge_tasks(db_session, account)] == ["completed", "open"]


async def test_a_signal_at_an_account_nobody_owns_nudges_nobody(db_session):
    account = await make_account(db_session, name="Acme", domain="acme.com")
    await sent(db_session, alert())
    assert await nudge_tasks(db_session, account) == []


async def test_an_account_with_an_sdr_but_no_ae_waits_for_annie_and_its_sdr_is_still_nudged(db_session):
    ae, sdr = await make_user(db_session, role="ae", name="Pravalika"), await make_user(db_session, role="sdr", name="Sandeep")
    account = await make_account(db_session, name="Acme", domain="acme.com", sdr_id=sdr)

    result = await sent(db_session, alert())

    signal = await one(db_session)
    assert (signal.triage, signal.company_id, result.unmatched) == ("unmatched", account, 1)  # Rakesh, 5 Nov: only an AE takes it off the list
    [task] = await nudge_tasks(db_session, account)
    assert task.assigned_to_id == sdr  # nothing lost meanwhile
    [row] = (await triage.listed(db_session, "unmatched", 50, 0, NOW)).items
    assert (row.ae, row.sdr.name, row.suggested_ae.name, row.suggested_sdr.name) == (None, "Sandeep", "Pravalika", "Sandeep")  # the account's SDR, the AE suggested

    await triage.assign(db_session, signal.id, None, sdr, "Annie", NOW)
    assert (await one(db_session)).triage == "unmatched"  # an SDR alone doesn't take it off
    await triage.assign(db_session, signal.id, ae, sdr, "Annie", NOW)
    assert (await one(db_session)).triage is None


async def test_the_rematch_tool_leaves_sdr_only_accounts_for_annie(db_session):
    sdr = await make_user(db_session, role="sdr", name="Sandeep")
    account = await make_account(db_session, name="Halfowned", domain="halfowned.com", sdr_id=sdr)
    await sent(db_session, alert(key="h", company="Halfowned"))
    await db_session.execute(update(IntentSignalRecord).values(triage="unmatched", company_id=None, domain=None))
    await db_session.execute(text("DELETE FROM tasks"))
    await db_session.commit()

    _, lines = await rematch.run(db_session, apply_it=False)
    assert "  to owners: 0" in lines and "  needs an AE (stays for Annie): 1" in lines and "    Halfowned (SDR Sandeep): 1 signal" in lines

    await rematch.run(db_session, apply_it=True)

    signal = await one(db_session)
    assert (signal.triage, signal.company_id) == ("unmatched", account)
    assert [row.assigned_to_id for row in await nudge_tasks(db_session, account)] == [sdr]


async def test_an_account_whose_ae_has_left_waits_for_a_new_ae_and_its_sdr_is_still_nudged(db_session):
    gone = await make_user(db_session, role="ae", name="Aaron Gone", is_active=False)
    ae, sdr = await make_user(db_session, role="ae", name="Pravalika"), await make_user(db_session, role="sdr", name="Sandeep")
    account = await make_account(db_session, name="Acme", domain="acme.com", assigned_to_id=gone, sdr_id=sdr)

    await sent(db_session, alert())

    signal = await one(db_session)
    assert (signal.triage, signal.company_id) == ("unmatched", account)
    assert [task.assigned_to_id for task in await nudge_tasks(db_session, account)] == [sdr]
    [row] = (await triage.listed(db_session, "unmatched", 50, 0, NOW)).items
    assert (row.owner_state, row.ae, row.sdr.name, row.suggested_ae.name, row.sdr_left) == ("ae_left", None, "Sandeep", "Pravalika", False)

    await triage.assign(db_session, signal.id, None, sdr, "Annie", NOW)
    assert (await one(db_session)).triage == "unmatched"  # the AE who left doesn't count
    await triage.assign(db_session, signal.id, ae, None, "Annie", NOW)
    assert (await one(db_session)).triage is None


async def test_an_sdr_who_has_left_is_replaced_by_a_suggestion(db_session):
    gone = await make_user(db_session, role="sdr", name="Aaron Gone", is_active=False)
    account = await make_account(db_session, name="Acme", domain="acme.com", sdr_id=gone)

    await sent(db_session, alert())

    assert (await one(db_session)).company_id == account
    assert await nudge_tasks(db_session, account) == []  # nobody active to nudge
    [row] = (await triage.listed(db_session, "unmatched", 50, 0, NOW)).items
    assert (row.owner_state, row.sdr, row.sdr_left) == ("no_owner", None, True)
    assert row.suggested_sdr is not None and row.suggested_sdr.id != gone


async def test_not_in_the_crm_only_when_no_account_matches_and_assign_uses_the_account_it_names(db_session):
    ae = await make_user(db_session, role="ae", name="Pravalika")
    account = await make_account(db_session, name="Verint", domain="verint.com")
    await sent(db_session, alert(company="Verint"), alert(key="x", company="Stranger", person="Raj", person_url="https://www.linkedin.com/in/raj"))
    # From before the account matching: on no account.
    await db_session.execute(update(IntentSignalRecord).values(triage="unmatched", company_id=None, domain=None))
    await db_session.commit()

    rows = {row.company_name: row for row in (await triage.listed(db_session, "unmatched", 50, 0, NOW)).items}
    assert (rows["Verint"].company_id, rows["Verint"].account_name, rows["Verint"].owner_state) == (account, "Verint", "no_owner")
    assert (rows["Stranger"].company_id, rows["Stranger"].owner_state) == (None, "not_in_crm")

    moved = await triage.assign(db_session, rows["Verint"].id, ae, None, "Annie", NOW)
    assert moved.account_id == account


async def test_someone_not_taking_new_accounts_is_never_suggested(db_session):
    from gtm.modules.accounts import suggest

    off = await make_user(db_session, role="ae", name="Aaron Off")  # first by name and fewest accounts: would be suggested
    await make_user(db_session, role="ae", name="Pravalika")
    await db_session.execute(text("UPDATE users SET takes_new_accounts = false WHERE id = :id"), {"id": off})
    owned = await make_account(db_session, name="Kept", domain="kept.com", assigned_to_id=off)
    await make_account(db_session, name="Acme", domain="acme.com")
    await db_session.commit()

    await sent(db_session, alert())

    [row] = (await triage.listed(db_session, "unmatched", 50, 0, NOW)).items
    assert row.suggested_ae.name == "Pravalika"
    assert (await suggest.suggester(db_session, sdr=False)).pick(off).name == "Pravalika"
    assert await db_session.scalar(text("SELECT assigned_to_id FROM companies WHERE id = :id"), {"id": owned}) == off  # what they own stays


async def test_the_rematch_tool_lists_accounts_whose_ae_has_left(db_session):
    gone = await make_user(db_session, role="ae", name="Aaron Gone", is_active=False)
    account = await make_account(db_session, name="Unit21", domain="unit21.ai", assigned_to_id=gone)
    await sent(db_session, alert(company="Unit21"))
    await db_session.execute(update(IntentSignalRecord).values(triage="unmatched", company_id=None, domain=None))
    await db_session.commit()

    _, lines = await rematch.run(db_session, apply_it=False)
    assert "  to owners: 0" in lines and "  AE has left (stays for Annie): 1" in lines and "    Unit21 (was Aaron Gone): 1 signal" in lines

    await rematch.run(db_session, apply_it=True)
    assert ((await one(db_session)).triage, (await one(db_session)).company_id) == ("unmatched", account)


def links_file(tmp_path, *rows: tuple[str, Any]) -> str:
    path = tmp_path / "links.csv"
    path.write_text("signal_company,account_id\n" + "".join(f"{company},{account or ''}\n" for company, account in rows))
    return str(path)


async def test_confirmed_links_place_signals_and_become_alternative_names(db_session, tmp_path):
    """Rakesh's cross-check, 5 Nov: a link pins the account by id, even past two accounts sharing a name, and is a rule from then on."""
    bhavya = await make_user(db_session, role="ae", name="Bhavya")
    coupa = await make_account(db_session, name="Coupa Software", domain="coupa.com", assigned_to_id=bhavya)
    await make_account(db_session, name="Coupa Software", domain="coupa-old.com")
    dfin = await make_account(db_session, name="DFIN", domain="dfinsolutions.com")
    gone = await make_account(db_session, name="Gone", domain="gone.com", deleted_at=NOW)
    await sent(
        db_session, alert(key="c1", company="Coupa"), alert(key="c2", company="Coupa Software", person="Raj", person_url="https://www.linkedin.com/in/raj"),
        alert(key="d1", company="Donnelley Financial Solutions (DFIN)", person="Kim", person_url="https://www.linkedin.com/in/kim"),
        alert(key="g1", company="Gone Corp", person="Lee", person_url="https://www.linkedin.com/in/lee"),
        alert(key="a1x", company="Ambience Healthcare", person="Ann", person_url="https://www.linkedin.com/in/ann"),
    )  # fmt: skip
    links = rematch.read_links(links_file(tmp_path, ("Coupa", coupa), ("Coupa Software", coupa), ("Donnelley Financial Solutions (DFIN)", dfin), ("Gone Corp", gone), ("Ambience Healthcare", None)))
    assert len(links) == 3  # no account_id: skipped; "Coupa" and "Coupa Software" are one name to matching

    _, lines = await rematch.run(db_session, apply_it=False, links=links)
    assert "  to owners: 2" in lines and "  no owner: 1" in lines and "  linked to an account that's gone: 1" in lines and "  not in the CRM: 1" in lines
    assert [line for line in lines if "confirmed" in line or "→" in line] == ["  By a confirmed link: 4, alternative names to save: 2", "    Coupa → Coupa Software", "    Donnelley Financial Solutions (DFIN) → DFIN"]
    assert (await db_session.get(AccountRecord, coupa)).alternative_names is None  # a dry run saves nothing

    await rematch.run(db_session, apply_it=True, links=links)

    by_key = {row.signal_key: row for row in (await db_session.scalars(select(IntentSignalRecord).execution_options(populate_existing=True))).all()}
    assert (by_key["c1"].triage, by_key["c1"].company_id, by_key["c2"].company_id) == (None, coupa, coupa)
    assert (by_key["d1"].triage, by_key["d1"].company_id) == ("unmatched", dfin)
    assert (by_key["g1"].company_id, by_key["a1x"].company_id) == (None, None)
    account = await db_session.get(AccountRecord, coupa, populate_existing=True)
    assert account.alternative_names == ["Coupa"]
    assert (await db_session.get(AccountRecord, dfin, populate_existing=True)).alternative_names == ["Donnelley Financial Solutions (DFIN)"]

    # From now on, a new signal by a saved name finds the account by itself. One another account also goes by still waits for a person.
    await sent(
        db_session, alert(key="d2", company="Donnelley Financial Solutions (DFIN)", person="Mo", person_url="https://www.linkedin.com/in/mo"),
        alert(key="c3", company="Coupa Software", person="Al", person_url="https://www.linkedin.com/in/al"),
    )  # fmt: skip
    newest = {row.signal_key: row for row in (await db_session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.signal_key.in_(("d2", "c3"))))).all()}
    assert (newest["d2"].company_id, newest["c3"].triage, newest["c3"].company_id) == (dfin, "unmatched", None)


def account_alert(**fields: Any) -> IncomingSignal:
    """As Sales Navigator sends an account-level alert: the company where the person goes, a /sales/company/ address, no company."""
    return alert(**{"type": "other", "salesnav_type": "ACCOUNT_SHARED_UPDATE", "kind": "alert", "person": "Aareon Group", "person_url": None, "company": None,
                    "company_url": "https://www.linkedin.com/sales/company/66703", "headline": "Aareon Group posted a new photo.", **fields})  # fmt: skip


def test_an_account_alerts_company_comes_from_its_person_or_headline():
    from gtm.modules.watchtower.account_alerts import as_account_alert, company_named

    suggested = as_account_alert(account_alert(person="Suggested account: Cornerstone OnDemand", salesnav_type="ACCOUNT_PREPARING_FOR_GROWTH"))
    assert (suggested.company, suggested.person, suggested.person_url) == ("Cornerstone OnDemand", None, None)
    assert company_named(None, "Suggested account: Cornerstone OnDemand is preparing for growth, job openings have accelerated.") == "Cornerstone OnDemand"
    assert company_named("", "Tipalti posted an update.") == "Tipalti"
    lead = alert(salesnav_type="LEAD_SHARED_UPDATE", company=None)
    assert as_account_alert(lead) is lead  # a person's alert is left as it came


async def test_an_account_alert_goes_to_the_account_it_names(db_session):
    ae = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Aareon Group", domain="aareon.com", assigned_to_id=ae)

    await sent(db_session, account_alert(key="aa1"), account_alert(key="cs1", person="Suggested account: Cornerstone OnDemand", headline="Suggested account: Cornerstone OnDemand is preparing for growth."))

    rows = {row.signal_key: row for row in (await db_session.scalars(select(IntentSignalRecord).execution_options(populate_existing=True))).all()}
    assert (rows["aa1"].triage, rows["aa1"].company_id, rows["aa1"].company_name, rows["aa1"].person) == (None, account, "Aareon Group", None)
    assert (rows["cs1"].triage, rows["cs1"].company_name, rows["cs1"].person) == ("unmatched", "Cornerstone OnDemand", None)  # not in the CRM: waits, named right
    [task] = await nudge_tasks(db_session, account)
    assert task.title == "Aareon Group has news on LinkedIn. Reach out while it's fresh."



async def test_an_account_alert_shows_in_engage_on_linkedin_for_its_owners(db_session):
    """Verify, rev 368: My day's tasks from signals are system tasks, hidden in production, so account news goes where person signals do."""
    from gtm.modules.linkedin_watch import engage

    ae, sdr = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr")
    await make_account(db_session, name="Aareon Group", domain="aareon.com", assigned_to_id=ae, sdr_id=sdr)

    await sent(db_session, account_alert(key="aa1"), account_alert(key="aa2", post_url="https://www.linkedin.com/feed/update/urn:li:activity:1", headline="Aareon Group posted an update."))

    assert await items_for(db_session, ae) == 2 and await items_for(db_session, sdr) == 2
    rows = {row.kind: row for row in (await engage.mine(db_session, ae, NOW)).engage}
    news = rows["account"]
    assert (news.person_name, news.person_url, news.account.name) == (None, "https://www.linkedin.com/sales/company/66703", "Aareon Group")
    assert news.why.startswith("Aareon Group has news on LinkedIn.")
    assert rows["post"].post_url == "https://www.linkedin.com/feed/update/urn:li:activity:1"  # a company post: comment on it
    assert all(check.kind != "account" for check in (await engage.checks_for(db_session, ae, NOW)).items)  # closed by hand


async def test_the_refile_tool_files_waiting_account_alerts_only_when_applied(db_session):
    from gtm.tools import refile_account_alerts as refile

    ae = await make_user(db_session, role="ae", name="Bhavya")
    account = await make_account(db_session, name="ECI Software Solutions", domain="ecisolutions.com", assigned_to_id=ae)
    await sent(db_session, account_alert(key="e1", person="ECI Software Solutions", headline="ECI Software Solutions posted a new photo."),
               alert(key="l1", salesnav_type="LEAD_SHARED_UPDATE", company=None, person="Adam Berry", person_url="https://www.linkedin.com/in/adam"))  # fmt: skip
    # As they came in before the rule: the company in the person field, nothing matched.
    await db_session.execute(update(IntentSignalRecord).values(triage="unmatched", company_id=None, domain=None, company_name=None))
    await db_session.execute(update(IntentSignalRecord).where(IntentSignalRecord.signal_key == "e1").values(person="ECI Software Solutions"))
    await db_session.execute(text("DELETE FROM engage_item"))
    await db_session.commit()

    lines = await refile.run(db_session, apply_it=False)
    assert lines[0] == "Account alerts waiting in Unmatched (dry run, nothing changed): 1 of 2"
    assert "    ECI Software Solutions → ECI Software Solutions: to owners (ECI Software Solutions)" in lines and "  to owners: 1" in lines
    await db_session.rollback()
    assert (await db_session.scalar(select(IntentSignalRecord).where(IntentSignalRecord.signal_key == "e1"))).person == "ECI Software Solutions"

    await refile.run(db_session, apply_it=True)

    rows = {row.signal_key: row for row in (await db_session.scalars(select(IntentSignalRecord).execution_options(populate_existing=True))).all()}
    assert (rows["e1"].triage, rows["e1"].company_id, rows["e1"].company_name, rows["e1"].person) == (None, account, "ECI Software Solutions", None)
    assert await items_for(db_session, ae) == 1  # it reaches Engage on LinkedIn too
    assert (rows["l1"].triage, rows["l1"].person) == ("unmatched", "Adam Berry")  # a person's alert is left alone


async def test_the_backfill_makes_the_missing_items_once_for_the_last_week_only(db_session):
    """Alerts that reached owners before account news came to Engage on LinkedIn (5 Nov): a dry run first, items for the AE and SDR when applied."""
    from gtm.tools import backfill_account_alert_items as backfill

    ae, sdr = await make_user(db_session, role="ae", name="Bhavya"), await make_user(db_session, role="sdr", name="Sandeep")
    await make_account(db_session, name="Aareon Group", domain="aareon.com", assigned_to_id=ae, sdr_id=sdr)
    await make_account(db_session, name="Unowned", domain="unowned.com")
    await sent(
        db_session, account_alert(key="new"), account_alert(key="old", person="Aareon Group", headline="Aareon Group posted an update."),
        account_alert(key="none", person="Unowned", headline="Unowned posted an update."), alert(key="lead", salesnav_type="LEAD_SHARED_UPDATE", company="Aareon Group", type="job_change"),
    )  # fmt: skip
    old = await db_session.scalar(select(IntentSignalRecord).where(IntentSignalRecord.signal_key == "old"))
    old.captured_at = NOW - timedelta(days=9)
    await db_session.execute(text("DELETE FROM engage_item"))
    await db_session.commit()

    lines = await backfill.run(db_session, apply_it=False, now=NOW)
    assert lines[0] == "Account alerts from the last 7 days (dry run, nothing changed): 2 on an account; 1 need items, 2 items to make"
    assert "    Aareon Group: for Bhavya, Sandeep" in lines and "    Bhavya: 1" in lines and "    Sandeep: 1" in lines
    assert await items_for(db_session, ae) == 0

    await backfill.run(db_session, apply_it=True, now=NOW)
    assert await items_for(db_session, ae) == 1 and await items_for(db_session, sdr) == 1  # the 9-day-old and the unowned ones get none
    again = await backfill.run(db_session, apply_it=True, now=NOW)
    assert again[0].endswith("0 need items, 0 items made") and await items_for(db_session, ae) == 1
