"""Review ask outcomes (D40-4): asks sent, answered, agreed and published per month and per client, the CSV, and who may read it. The date is passed in, never read from the clock."""
from __future__ import annotations

import uuid
from datetime import date

from gtm.modules.advocacy import review_ask_outcomes as outcomes
from gtm.modules.advocacy.models import AdvocacyAskRecord as Ask
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_user, token_for

TODAY = date(2026, 11, 17)
MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/advocacy/review-asks/outcomes"


async def _ask(session, account, kind, status, on):
    session.add(Ask(id=uuid.uuid4(), account_id=account, kind=kind, status=status, asked_on=on))


def test_months_step_back_across_a_year_end():
    assert outcomes.first_of_month(date(2027, 1, 20), 0) == date(2027, 1, 1)
    assert outcomes.first_of_month(date(2027, 1, 20), 2) == date(2026, 11, 1)
    assert outcomes.first_of_month(date(2026, 11, 30), 11) == date(2025, 12, 1)


async def test_the_report_counts_each_ending_per_month_and_per_client_and_keeps_empty_months(db_session):
    encore, other = await make_account(db_session, name="Encore Co"), await make_account(db_session, name="=Evil Co")
    for account, kind, status, on in (
        (encore, "review", "done", date(2026, 11, 2)), (encore, "review", "agreed", date(2026, 9, 10)), (encore, "review", "declined", date(2026, 9, 12)),
        (other, "review", "asked", date(2026, 11, 5)), (other, "review", "no_response", date(2026, 9, 1)),
        (other, "case_study", "done", date(2026, 11, 6)),  # another kind: left out by default
        (other, "review", "done", date(2026, 5, 31)),  # before the window (6 months back from Nov = from 1 Jun)
        (other, "review", "done", date(2026, 11, 20)),  # after the day given: not yet
    ):
        await _ask(db_session, account, kind, status, on)
    await db_session.flush()
    report = await outcomes.outcomes(db_session, 6, "review", TODAY)
    assert (report.since, report.until) == (date(2026, 6, 1), TODAY)
    assert [m.month for m in report.months] == [date(2026, m, 1) for m in (11, 10, 9, 8, 7, 6)]
    nov, october, sep = report.months[0], report.months[1], report.months[2]
    assert (nov.asked, nov.answered, nov.agreed, nov.published, nov.still_open) == (2, 1, 1, 1, 1)
    assert october.asked == 0
    assert (sep.asked, sep.answered, sep.agreed, sep.declined, sep.no_response) == (3, 2, 1, 1, 1)
    t = report.totals
    assert (t.asked, t.answered, t.agreed, t.published, t.declined, t.no_response, t.still_open) == (5, 3, 2, 1, 1, 1, 1)
    clients = {c.account.name: c for c in report.clients}
    assert (clients["Encore Co"].asked, clients["Encore Co"].published, clients["Encore Co"].last_asked_on) == (3, 1, date(2026, 11, 2))
    assert [c.account.name for c in report.clients] == ["Encore Co", "=Evil Co"]  # most asks first
    assert (await outcomes.outcomes(db_session, 6, "all", TODAY)).totals.asked == 6  # the case-study ask counts when every kind is asked for
    assert len((await outcomes.outcomes(db_session, 99, "review", TODAY)).months) == outcomes.MAX_MONTHS


async def test_the_csv_has_one_row_per_client_per_month_and_a_formula_name_stays_text(db_session):
    encore, evil = await make_account(db_session, name="Encore Co"), await make_account(db_session, name="=Evil Co")
    await _ask(db_session, encore, "review", "done", date(2026, 11, 2))
    await _ask(db_session, evil, "review", "asked", date(2026, 11, 5))
    await db_session.flush()
    lines = outcomes.to_csv(await outcomes.outcomes(db_session, 3, "review", TODAY)).splitlines()
    assert lines[0] == "Month,Client,Asked,Answered,Agreed,Published,Declined,No response,Still open"
    assert lines[1:] == ["2026-11,'=Evil Co,1,0,0,0,0,0,1", "2026-11,Encore Co,1,1,1,1,0,0,0"]  # by name inside a month


async def test_only_marketing_reads_the_outcomes_and_the_export_is_csv(api, db_session):
    marketing = await make_user(db_session, role="marketing")
    mine = {**bearer(token_for(marketing, "marketing")), **MARKETING}
    got = await api.get(URL, headers=mine)
    assert got.status_code == 200 and got.json()["totals"]["asked"] == 0 and len(got.json()["months"]) == 6
    out = await api.get(f"{URL}/export?months=3", headers=mine)
    assert out.status_code == 200 and out.headers["content-type"].startswith("text/csv") and "review-ask-outcomes-" in out.headers["content-disposition"]
    assert out.text.lstrip("﻿").startswith("Month,Client,Asked")
    for role in ("ae", "sdr", "viewer"):
        user = await make_user(db_session, role=role)
        headers = {**bearer(token_for(user, role)), **MARKETING}
        assert [(await api.get(URL, headers=headers)).status_code, (await api.get(f"{URL}/export", headers=headers)).status_code] == [403, 403], role
