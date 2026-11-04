"""Email is private to the people on it, and a private mailbox only maps (Rakesh, 4 Nov; Bhavya's bell showed his threads).

Per role: an SDR who owns the prospect but wasn't on the email, an AE who was, an admin who wasn't, and the private
mailbox's owner. Rows logged before the rule get it as they're read; nothing is deleted or rewritten.
"""
from __future__ import annotations

import json

from sqlalchemy import text

from gtm.modules.alerts.replies import reply_alerts
from gtm.modules.context import service as context
from gtm.modules.mailboxes import privacy
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for

SECRET = "Soren investments"


async def _people(db):
    rakesh = await make_user(db, role="admin", email="rakesh@beacon.test")
    bhavya = await make_user(db, role="sdr", email="bhavya@beacon.test")
    pravalika = await make_user(db, role="ae", email="pravalika@beacon.test")
    annie = await make_user(db, role="admin", email="annie@beacon.test")
    await db.execute(text("UPDATE private_mailboxes SET user_ids = CAST(:ids AS jsonb) WHERE id = 1"), {"ids": json.dumps([str(rakesh)])})
    account = await make_account(db, name="Soren", domain="soren.example", assigned_to_id=pravalika)
    abhishek = await make_prospect(db, account, first_name="Abhishek", email="abhishek@soren.example", sdr_id=bhavya, assigned_to_id=pravalika)
    return rakesh, bhavya, pravalika, annie, account, abhishek


def _from_mailbox(owner, address: str) -> dict:
    return {"synced_by_user_id": str(owner), "synced_by_email": address, "gmail_thread_id": "t1"}


async def test_a_reply_is_told_only_to_people_on_the_email_and_never_from_a_private_mailbox(db_session):
    rakesh, bhavya, pravalika, _, _, abhishek = await _people(db_session)
    await db_session.commit()

    # Into Rakesh's private mailbox: nobody hears, though Bhavya owns Abhishek (her bell's "Abhishek replied").
    assert await reply_alerts(db_session, contact_id=abhishek, received_by=rakesh, key="m1", on_email=("abhishek@soren.example", "rakesh@beacon.test")) == []
    # Into Pravalika's mailbox with Bhavya on it: Bhavya hears.
    [told] = await reply_alerts(db_session, contact_id=abhishek, received_by=pravalika, key="m2", on_email=("abhishek@soren.example", "pravalika@beacon.test", "bhavya@beacon.test"))
    assert told.user_id == bhavya
    # Bhavya wasn't on it: nobody hears.
    assert await reply_alerts(db_session, contact_id=abhishek, received_by=pravalika, key="m3", on_email=("abhishek@soren.example", "pravalika@beacon.test")) == []
    # Instantly is no one's mailbox: the owner hears, as before.
    assert [a.user_id for a in await reply_alerts(db_session, contact_id=abhishek, received_by=None, key="instantly:e1")] == [bhavya]


async def test_old_reply_alerts_show_only_to_people_on_the_email_in_the_inbox(api, db_session):
    rakesh, bhavya, pravalika, annie, _, abhishek = await _people(db_session)
    on_rakesh = await add_activity(db_session, contact_id=abhishek, type="email", email_message_id="<m1@soren>", email_subject=SECRET, content="Numbers attached.",
                                   email_from="abhishek@soren.example", email_to="rakesh@beacon.test", metadata=_from_mailbox(rakesh, "rakesh@beacon.test"))  # fmt: skip
    assert on_rakesh
    await add_activity(db_session, contact_id=abhishek, type="email", email_message_id="<m2@soren>", email_subject="Pilot", email_from="abhishek@soren.example",
                       email_to="pravalika@beacon.test", email_cc="bhavya@beacon.test", metadata=_from_mailbox(pravalika, "pravalika@beacon.test"))  # fmt: skip
    await add_activity(db_session, contact_id=abhishek, type="email", email_message_id="<m3@soren>", email_subject="Pricing", email_from="abhishek@soren.example",
                       email_to="pravalika@beacon.test", metadata=_from_mailbox(pravalika, "pravalika@beacon.test"))  # fmt: skip

    async def alert(user, key: str) -> str:
        return str(await insert_row(db_session, "notifications", user_id=user, type="reply_received", title="Abhishek replied", dedup_key=f"alert:reply:{key}",
                                    action_payload=json.dumps({"contact_id": str(abhishek)}), created_at=utc_now_naive()))  # fmt: skip

    hidden = {await alert(bhavya, "<m1@soren>"), await alert(bhavya, "<m3@soren>")}
    shown = {await alert(bhavya, "<m2@soren>"), await alert(bhavya, "instantly:e1")}
    annies = await alert(annie, "<m3@soren>")
    rakeshs = await alert(rakesh, "<m1@soren>")
    await db_session.commit()

    async def inbox(user, role):
        headers = bearer(token_for(user, role))
        return {i["id"] for i in (await api.get("/api/v2/inbox?box=action", headers=headers)).json()["items"]}, (await api.get("/api/v2/inbox/counts", headers=headers)).json()

    ids, counts = await inbox(bhavya, "sdr")
    assert ids == shown and not ids & hidden and counts["action"] == 2
    assert (await inbox(annie, "admin"))[0] == set() and annies  # an admin not on it sees nothing
    assert (await inbox(rakesh, "admin"))[0] == {rakeshs}  # his own mailbox's
    # Hidden ones can't be acted on either.
    assert (await api.post(f"/api/v2/inbox/{next(iter(hidden))}/done", headers=bearer(token_for(bhavya, "sdr")))).status_code == 404
    left = (await db_session.execute(text("select count(*) from notifications"))).scalar_one()
    assert left == 6  # nothing deleted


async def test_a_private_mailboxs_email_is_a_stub_to_everyone_but_its_owner(api, db_session):
    rakesh, bhavya, pravalika, annie, account, abhishek = await _people(db_session)
    deal = await make_deal(db_session, account, name="Soren - Beacon", assigned_to_id=pravalika)
    await add_activity(db_session, contact_id=abhishek, deal_id=deal, type="email", source="personal_email_sync", email_message_id="<m1@soren>",
                       email_subject=SECRET, content="Our fund's numbers.", ai_summary="Discussing the fund", email_from="abhishek@soren.example",
                       email_to="rakesh@beacon.test", metadata=_from_mailbox(rakesh, "rakesh@beacon.test"))  # fmt: skip
    await db_session.commit()

    for user, role in ((bhavya, "sdr"), (pravalika, "ae"), (annie, "admin")):
        headers = bearer(token_for(user, role))
        for url in (f"/api/v2/timeline/prospects/{abhishek}", f"/api/v2/timeline/accounts/{account}", f"/api/v2/timeline/deals/{deal}", f"/api/v2/deals/{deal}/emails"):
            response = await api.get(url, headers=headers)
            assert response.status_code == 200, url
            said = response.text
            assert SECRET not in said and "fund" not in said and privacy.STUB in said, (role, url)
    [event] = (await api.get(f"/api/v2/timeline/prospects/{abhishek}", headers=bearer(token_for(bhavya, "sdr")))).json()["items"]
    assert (event["title"], event["body"], event["prospect"]["name"].split()[0]) == (privacy.STUB, None, "Abhishek")  # still mapped to him

    mine = bearer(token_for(rakesh, "admin"))
    [event] = (await api.get(f"/api/v2/timeline/prospects/{abhishek}", headers=mine)).json()["items"]
    assert (event["title"], event["body"]) == (SECRET, "Our fund's numbers.")
    [thread] = (await api.get(f"/api/v2/deals/{deal}/emails", headers=mine)).json()
    assert thread["messages"][0]["subject"] == SECRET


async def test_no_ai_reads_a_private_mailbox_and_the_list_is_one_row(db_session):
    rakesh, _, pravalika, _, account, abhishek = await _people(db_session)
    await add_activity(db_session, contact_id=abhishek, type="email", source="personal_email_sync", email_message_id="<m1@soren>", email_subject=SECRET,
                       content="Our fund's numbers.", email_from="abhishek@soren.example", metadata=_from_mailbox(rakesh, "rakesh@beacon.test"))  # fmt: skip
    await add_activity(db_session, contact_id=abhishek, type="email", source="personal_email_sync", email_message_id="<m2@soren>", email_subject="Pilot dates",
                       content="Tuesday works.", email_from="abhishek@soren.example", metadata=_from_mailbox(pravalika, "pravalika@beacon.test"))  # fmt: skip
    await db_session.commit()

    said = json.dumps(await context.for_contact(db_session, abhishek, utc_now_naive()), default=str)
    assert "Pilot dates" in said and SECRET not in said and "fund" not in said
    assert await privacy.private_users(db_session) == {rakesh}
    assert await privacy.is_private(db_session, rakesh) and not await privacy.is_private(db_session, pravalika)
    assert (await db_session.execute(text("select count(*) from private_mailboxes"))).scalar_one() == 1
