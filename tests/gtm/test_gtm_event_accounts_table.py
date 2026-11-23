"""The event Accounts tab's table (feedback item 2, Annie, 24 Nov 2026): owners to filter and bulk-assign by, and Not a fit from the row.

The row's Not a fit dropdown uses the one Not a fit that exists (POST /accounts/not-a-fit: Annie and admins). Rakesh's rule: it only sets the status and
rejects the people; it NEVER ends, pauses or stops a campaign. The rep ends campaigns themselves.
"""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_events_accounts import approve_all, make_event, who
from tests.gtm.test_gtm_outreach import company_for, email_step, enrolled, person, rep_actor, sequence_with

WHY = "They build everything in-house, no services team."


async def _on_the_list(api, session):
    """A rep's account with two people in a running campaign, on an event list (approved), and the admin who runs the list."""
    rep = await rep_actor(session)
    company = await company_for(session, rep)
    sequence = await sequence_with(session, rep, [email_step(), email_step(2)])
    people = [await person(session, rep, company, name) for name in ("Ann", "Bea")]
    enrollments = [(await enrolled(session, rep, sequence, contact)).id for contact in people]
    domain = (await session.get(AccountRecord, company)).domain
    _, admin = await who(session)
    event = await make_event(session)
    assert (await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": [{"company": "Acme", "domain": domain}]}, headers=admin)).status_code == 201
    await approve_all(session)
    row = (await session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == event))).one()
    return rep, company, people, enrollments, event, row, admin


async def _item(api, event, headers):
    return (await api.get(f"/api/v2/events/{event}/accounts", headers=headers)).json()["items"][0]


async def test_not_a_fit_from_the_event_row_sets_the_status_and_ends_no_campaign(api, db_session):
    _, company, people, enrollments, event, row, admin = await _on_the_list(api, db_session)
    assert (await _item(api, event, admin))["status"] != "not_a_fit"
    marked = await api.post("/api/v2/accounts/not-a-fit", json={"ids": [str(company)], "reason": WHY}, headers=admin)
    assert marked.status_code == 200 and marked.json()["changed"] == 1
    db_session.expire_all()
    # The row now says Not a fit, and the account stays on the event list.
    item = await _item(api, event, admin)
    assert item["status"] == "not_a_fit" and item["id"] == str(row.id)
    assert (await db_session.get(AccountRecord, company)).account_status == "not_a_fit"
    assert {(await db_session.get(ProspectRecord, p)).prospect_status for p in people} == {"rejected"}
    # Nothing was ended, paused or stopped: every enrollment is still active, and no campaign was touched by it.
    statuses = [(await db_session.get(EnrollmentRecord, e, populate_existing=True)).status for e in enrollments]
    assert statuses == ["active", "active"]
    marks = (await db_session.execute(select(EnrollmentRecord.stopped_at, EnrollmentRecord.stop_reason, EnrollmentRecord.paused_until, EnrollmentRecord.pause_reason, EnrollmentRecord.completed_at).where(EnrollmentRecord.id.in_(enrollments)))).all()
    assert [tuple(m) for m in marks] == [(None,) * 5, (None,) * 5]


async def test_only_admins_and_annie_mark_not_a_fit_so_a_rep_is_refused_and_nothing_changes(api, db_session):
    rep, company, _, enrollments, event, _, admin = await _on_the_list(api, db_session)
    rep_headers = bearer(token_for(rep.user_id, "ae"))
    refused = await api.post("/api/v2/accounts/not-a-fit", json={"ids": [str(company)], "reason": WHY}, headers=rep_headers)
    assert refused.status_code == 403
    assert (await _item(api, event, admin))["status"] != "not_a_fit"
    assert [(await db_session.get(EnrollmentRecord, e, populate_existing=True)).status for e in enrollments] == ["active", "active"]


async def test_the_rows_owners_are_what_the_table_filters_and_bulk_assigns_by(api, db_session):
    _, _, _, _, event, row, admin = await _on_the_list(api, db_session)
    ae, sdr = await make_user(db_session, role="ae", name="Ada Owner"), await make_user(db_session, role="sdr", name="Sam Owner")
    await db_session.commit()
    first = await _item(api, event, admin)
    assert first["ae"]["name"] != "Ada Owner"
    # The same endpoint the picker uses, row by row, is what a bulk assign calls: the event's owner, never the account's.
    for body in ({"set_ae": True, "ae_id": str(ae)}, {"set_sdr": True, "sdr_id": str(sdr)}):
        assert (await api.put(f"/api/v2/events/{event}/accounts/{row.id}/owners", json=body, headers=admin)).status_code == 204
    item = await _item(api, event, admin)
    assert item["ae"]["id"] == str(ae) and item["sdr"]["id"] == str(sdr) and item["unowned"] is False
    assert (await api.put(f"/api/v2/events/{event}/accounts/{row.id}/owners", json={"set_sdr": True, "sdr_id": None}, headers=admin)).status_code == 204
    assert (await _item(api, event, admin))["sdr"] is None  # the Unassigned option: the SDR slot is empty
