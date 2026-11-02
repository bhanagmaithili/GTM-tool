"""A wrong link stored in the data just doesn't show: the deal's stakeholders, Emails tab, Meetings tab and timeline read
through the account check, and nothing is deleted from anyone's own history."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for


async def _get(api, token: str, path: str):
    response = await api.get(path, headers=bearer(token))
    assert response.status_code == 200, response.text
    return response.json()


async def test_the_deal_pages_leave_out_what_a_wrong_link_brought_and_keep_it_in_the_data(api, db_session):
    now = utc_now_naive()
    rep = await make_user(db_session, name="Rae Rep", email="rae@beacon.li")
    hub = await make_account(db_session, name="Hubspoke Systems", domain="hubspoke.example")
    other = await make_account(db_session, name="Otherwise Inc", domain="otherwise.example")
    deal = await make_deal(db_session, hub, name="Hubspoke - Beacon")
    own = await make_prospect(db_session, hub, first_name="Ana", last_name="Buyer", email="ana@hubspoke.example")
    lone = await make_prospect(db_session, hub, first_name="Sam", last_name="Subsidiary", email="sam@lone.example")  # filed under the account, on a lone domain
    advisor = await make_prospect(db_session, None, first_name="Ada", last_name="Advisor", email="ada@consulting.example")
    teammate = await make_prospect(db_session, None, first_name="Tom", last_name="Mate", email="tom@beacon.li")
    stranger = await make_prospect(db_session, other, first_name="Vic", last_name="Stranger", email="vic@otherwise.example")
    for person in (own, lone, teammate, stranger):
        await link_stakeholder(db_session, deal, person)
    await link_stakeholder(db_session, deal, advisor, role="advisor")  # someone chose it

    async def mail(subject: str, contact, sender: str, recipient: str, days: int):
        await add_activity(db_session, deal_id=deal, contact_id=contact, type="email", source="personal_email_sync", email_subject=subject, email_from=sender,
                           email_to=recipient, created_at=now - timedelta(days=days), metadata={"gmail_thread_id": subject})  # fmt: skip

    await mail("Pricing", own, "rae@beacon.li", "ana@hubspoke.example", 3)
    await mail("From the stranger", stranger, "vic@otherwise.example", "rae@beacon.li", 2)
    await mail("No contact, another account", None, "rae@beacon.li", "someone@otherwise.example", 1)
    for title, attendee, days in (("Hubspoke call", "ana@hubspoke.example", 5), ("Otherwise call", "vic@otherwise.example", 6)):
        await insert_row(db_session, "meetings", title=title, deal_id=deal, company_id=hub, scheduled_at=now - timedelta(days=days), manually_linked=False,
                         attendees=[{"email": attendee}, {"email": "rae@beacon.li"}], status="completed")  # fmt: skip
    await db_session.commit()
    token = token_for(rep)

    record = await _get(api, token, f"/api/v2/deals/{deal}")
    assert sorted(person["name"] for person in record["stakeholders"]) == ["Ada Advisor", "Ana Buyer", "Sam Subsidiary"]
    assert [thread["subject"] for thread in await _get(api, token, f"/api/v2/deals/{deal}/emails")] == ["Pricing"]
    meetings = await _get(api, token, f"/api/v2/deals/{deal}/meetings")
    assert [meeting["title"] for meeting in meetings["past"]] == ["Hubspoke call"]
    timeline = await _get(api, token, f"/api/v2/timeline/deals/{deal}")
    titles = {item["title"] for item in timeline["items"]}
    assert {"Pricing", "Hubspoke call"} <= titles and not titles & {"From the stranger", "No contact, another account", "Otherwise call"}

    # Nothing was deleted: the links and the mail are all still there.
    assert (await db_session.execute(text("SELECT count(*) FROM deal_contacts WHERE deal_id = :d"), {"d": deal})).scalar_one() == 5
    assert (await db_session.execute(text("SELECT count(*) FROM activities WHERE deal_id = :d AND type = 'email'"), {"d": deal})).scalar_one() == 3
    assert (await db_session.execute(text("SELECT count(*) FROM meetings WHERE deal_id = :d"), {"d": deal})).scalar_one() == 2
