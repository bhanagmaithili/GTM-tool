"""The timeline narrows to the kinds of event asked for, and shows an email whole with who it went to."""
from __future__ import annotations

from datetime import timedelta

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, make_account, make_prospect, make_user, token_for


async def test_the_prospect_timeline_filters_by_kind_and_shows_the_whole_email(api, db_session):
    user = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Appian", domain="appian.com")
    dana = await make_prospect(db_session, account, first_name="Dana", email="dana@appian.com")
    now = utc_now_naive()
    body = "Hi Dana,\n" + "We'd love to show you the pilot. " * 60
    await add_activity(db_session, contact_id=dana, type="email", content=body, email_subject="Pilot", email_from="riley@beacon.li",
                       email_to="dana@appian.com", email_cc="priya@appian.com", created_at=now - timedelta(minutes=4))  # fmt: skip
    await add_activity(db_session, contact_id=dana, type="call", call_outcome="connected", recording_url="https://calls.example/1", created_at=now - timedelta(minutes=3))
    await add_activity(db_session, contact_id=dana, type="linkedin", content="Connection accepted", created_at=now - timedelta(minutes=2))
    await add_activity(db_session, contact_id=dana, type="comment", content="Wants a pilot in Q1", created_at=now - timedelta(minutes=1))
    await add_activity(db_session, contact_id=dana, type="field_change", content="Status: New → Working", created_at=now)
    await db_session.commit()
    headers, url = bearer(token_for(user, "sdr")), f"/api/v2/timeline/prospects/{dana}"

    every = (await api.get(url, headers=headers)).json()["items"]
    assert [e["kind"] for e in every] == ["field_change", "comment", "linkedin", "call", "email"]
    email = every[-1]
    assert email["body"] == body.strip() and len(email["body"]) > 600
    assert (email["details"]["email_to"], email["details"]["email_cc"]) == ("dana@appian.com", "priya@appian.com")
    assert every[-2]["details"]["recording_url"] == "https://calls.example/1"

    async def kinds(*wanted: str) -> list[str]:
        return [e["kind"] for e in (await api.get(url, params={"kind": list(wanted)}, headers=headers)).json()["items"]]

    assert await kinds("email", "call") == ["call", "email"]
    assert await kinds("linkedin") == ["linkedin"]
    assert await kinds("comment", "change") == ["field_change", "comment"]
    assert await kinds("meeting") == []
    assert (await api.get(url, params={"kind": "sms"}, headers=headers)).status_code == 422
