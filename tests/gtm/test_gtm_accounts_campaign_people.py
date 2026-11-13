"""Adding accounts' people to a sequence from the Accounts page (13 Nov 2026): who is offered, the filter for accounts with someone free, and what Pause would stop."""
from __future__ import annotations

from sqlalchemy import update

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_sequences import CALL, live


async def _enrol(db_session, sequence_id, prospect_id, user_id, status="active"):
    import uuid

    db_session.add(EnrollmentRecord(contact_id=prospect_id, sequence_id=uuid.UUID(sequence_id), workspace="sales", enrolled_by=user_id, enrolled_at=utc_now_naive(), status=status))


async def test_the_filter_and_the_people_of_selected_accounts(api, db_session):
    rep = await make_user(db_session, role="admin", name="Add Rep")
    token = bearer(token_for(rep, "admin"))
    sequence = await live(api, token, [CALL])
    free = await make_account(db_session, name="Free Co", domain="freeco.com", assigned_to_id=rep)
    busy = await make_account(db_session, name="Busy Co", domain="busyco.com", assigned_to_id=rep)
    mixed = await make_account(db_session, name="Mixed Co", domain="mixedco.com", assigned_to_id=rep)
    empty = await make_account(db_session, name="Empty Co", domain="emptyco.com", assigned_to_id=rep)
    gone = await make_account(db_session, name="Gone Co", domain="goneco.com", assigned_to_id=rep)
    a = await make_prospect(db_session, free, first_name="A")
    b = await make_prospect(db_session, busy, first_name="B")
    c = await make_prospect(db_session, mixed, first_name="C")
    d = await make_prospect(db_session, mixed, first_name="D")
    e = await make_prospect(db_session, gone, first_name="E")
    await _enrol(db_session, sequence, b, rep)
    await _enrol(db_session, sequence, c, rep, status="completed")
    await db_session.execute(update(AccountRecord).where(AccountRecord.id == gone).values(deleted_at=utc_now_naive()))
    await db_session.commit()

    listed = await api.get("/api/v2/accounts", params={"limit": 100, "outreach": "people_free"}, headers=token)
    assert listed.status_code == 200, listed.text
    assert {row["id"] for row in listed.json()["items"]} == {str(free), str(mixed)}  # busy: everyone in a sequence; empty: nobody; gone: not listed

    ids = [str(x) for x in (free, busy, mixed, empty, gone)]
    everyone = (await api.post("/api/v2/accounts/campaign-people", json={"account_ids": ids}, headers=token)).json()
    assert set(everyone["prospect_ids"]) == {str(a), str(b), str(c), str(d)}  # the gone account's person is left out
    assert (everyone["people"], everyone["accounts"], everyone["accounts_without_people"], everyone["running"]) == (4, 5, 2, 1)
    only_free = (await api.post("/api/v2/accounts/campaign-people", json={"account_ids": ids, "only_free": True}, headers=token)).json()
    assert set(only_free["prospect_ids"]) == {str(a), str(d)}  # c finished a sequence once, so is not free
    assert only_free["accounts_without_people"] == 3
    assert e  # the person on the gone account exists
