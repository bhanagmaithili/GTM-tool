"""Email history imported from Instantly says what happened in `event`, not `event_type`, and it still has to read right."""
from __future__ import annotations

from gtm.modules.intent import people
from tests.gtm.factories import add_activity, bearer, make_account, make_prospect, make_user, token_for


async def test_the_call_brief_shows_an_imported_email_as_the_last_one_sent(api, db_session):
    user = await make_user(db_session, role="admin")
    account = await make_account(db_session, name="History", domain="history.com")
    person = await make_prospect(db_session, account, first_name="Ann", email="ann@history.com")
    await add_activity(db_session, contact_id=person, type="email", source="instantly", email_subject="Our first note", metadata={"event": "sent"})
    await db_session.commit()

    response = await api.get(f"/api/v2/calls/brief/{person}", headers=bearer(token_for(user)))

    assert response.status_code == 200, response.text
    assert response.json()["last_email"]["subject"] == "Our first note"


async def test_a_reply_in_imported_history_counts_as_having_talked_to_them(db_session):
    account = await make_account(db_session, name="History", domain="history.com")
    replied = await make_prospect(db_session, account, first_name="Ann", email="ann@history.com", title="Analyst")
    await make_prospect(db_session, account, first_name="Bo", email="bo@history.com", title="Analyst")
    await add_activity(db_session, contact_id=replied, type="email", source="instantly", metadata={"event": "replied"})
    await db_session.commit()

    assert [person["email"] for person in await people.who_to_contact(db_session, account)] == ["ann@history.com"]
