"""Spec 53.3: a deal's Emails tab and its Activity show the same email, all of it, to its end."""
from __future__ import annotations

from datetime import timedelta

from gtm.modules.deals import files as deal_files
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, make_account, make_deal, make_prospect, make_user, token_for

LONG = "Hi Riley,\n" + "Here is a long paragraph about the pilot. " * 200 + "\nBest, Dana at the very end\n\nOn Mon, Riley wrote:\n> Any news?"


async def test_emails_and_activity_show_the_whole_email(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Kyriba", domain="kyriba.com")
    dana = await make_prospect(db_session, account, first_name="Dana", email="dana@kyriba.com")
    deal = await make_deal(db_session, account, name="Kyriba - Beacon")
    await add_activity(
        db_session, deal_id=deal, contact_id=dana, type="email", source="personal_email_sync", content=LONG, email_subject="Pilot",
        email_from="dana@kyriba.com", email_to="riley@beacon.li", created_at=utc_now_naive() - timedelta(minutes=5),
    )  # fmt: skip
    assert len(LONG) > 6000

    [thread] = await deal_files.email_threads(db_session, deal)
    assert thread.messages[0].body == LONG.strip()
    assert len(thread.messages[0].preview or "") == deal_files.PREVIEW

    items = (await api.get(f"/api/v2/timeline/deals/{deal}", headers=bearer(token))).json()["items"]
    [email] = [item for item in items if item["kind"] == "email"]
    assert email["body"] == thread.messages[0].body
