"""A rep's activity history: their own emails, calls, LinkedIn, meetings, notes and changes, filterable by kind and date.
A rep reads only their own, an admin anyone's, and mail and meetings show only where the viewer may see them."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for

ROLES = {"john": "ae", "bhavya": "sdr", "annie": "admin", "rakesh": "admin"}


async def _people(db):
    p = {who: await make_user(db, role=role, email=f"{who}@beacon.test", name=who.capitalize()) for who, role in ROLES.items()}
    await db.execute(text("UPDATE unsynced_mailboxes SET user_ids = CAST(:ids AS jsonb) WHERE id = 1"), {"ids": json.dumps([str(p["rakesh"])])})
    p["account"] = await make_account(db, name="Acme", domain="acme.example", assigned_to_id=p["john"], sdr_id=p["bhavya"])
    p["dana"] = await make_prospect(db, p["account"], first_name="Dana", email="dana@acme.example", assigned_to_id=p["john"])
    p["deal"] = await make_deal(db, p["account"], name="Acme - Beacon", assigned_to_id=p["john"])
    return p


async def _history(api, p, who: str, of: str, **params):
    return await api.get(f"/api/v2/timeline/reps/{p[of]}", headers=bearer(token_for(p[who], ROLES[who])), params=params)


def _titles(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [item["title"] for item in response.json()["items"]]


async def test_a_reps_history_is_their_own_work_of_every_kind_newest_first(api, db_session):
    p = await _people(db_session)
    now = utc_now_naive()
    at = lambda hours: now - timedelta(hours=hours)  # noqa: E731
    mine = {"created_by_id": p["john"], "contact_id": p["dana"]}
    await add_activity(db_session, type="call", call_outcome="answered", created_at=at(1), **mine)
    await add_activity(db_session, type="email", email_subject="Pilot dates", email_from="john@beacon.test", email_to="dana@acme.example", created_at=at(2), **mine)
    await add_activity(db_session, type="linkedin_message", created_at=at(3), **mine)
    await add_activity(db_session, type="note", content="Champion is Dana", created_at=at(4), **mine)
    await add_activity(db_session, type="stage_change", deal_id=p["deal"], created_by_id=p["john"], created_at=at(5))
    # Aircall put John on this call; nobody made it in the CRM.
    await add_activity(db_session, type="call", call_outcome="voicemail", aircall_user_name="john", contact_id=p["dana"], created_at=at(6))
    await insert_row(db_session, "meetings", title="Acme demo", company_id=p["account"], deal_id=p["deal"], owner_user_id=p["john"], scheduled_at=at(7),
                     attendees=[{"email": "dana@acme.example"}], status="completed", manually_linked=False, created_at=at(7), updated_at=at(7))  # fmt: skip
    # Bhavya's, not John's.
    await add_activity(db_session, type="call", call_outcome="answered", created_by_id=p["bhavya"], contact_id=p["dana"], created_at=at(1))
    await add_activity(db_session, type="call", call_outcome="answered", aircall_user_name="Bhavya", contact_id=p["dana"], created_at=at(1))
    await db_session.commit()

    titles = _titles(await _history(api, p, "john", "john"))
    assert titles == ["Call · answered", "Pilot dates", "Linkedin message", "Note", "Stage change", "Call · voicemail", "Acme demo"]
    assert _titles(await _history(api, p, "john", "john", q="acme demo")) == ["Acme demo"]  # a meeting by its title, once
    assert _titles(await _history(api, p, "john", "john", q="acme", kind="meeting")) == ["Acme demo"]  # and by its account
    first = (await _history(api, p, "john", "john")).json()["items"][0]
    assert first["account"] == {"id": str(p["account"]), "name": "Acme"} and first["prospect"]["name"].startswith("Dana")

    # Paging reads it all once, in order.
    seen, cursor = [], None
    while True:
        page = (await _history(api, p, "john", "john", limit=2, **({"cursor": cursor} if cursor else {}))).json()
        seen += [item["title"] for item in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    assert seen == titles


async def test_kinds_and_days_narrow_it(api, db_session):
    p = await _people(db_session)
    await db_session.execute(text("UPDATE workspace_settings SET analytics_settings = jsonb_set(COALESCE(analytics_settings, '{}')::jsonb, '{workspace_timezone}', '\"America/Los_Angeles\"')"))
    # 3 Nov in Pacific runs from 07:00 UTC on 3 Nov to 08:00 UTC on 4 Nov (the clocks went back on 1 Nov).
    late_on_the_3rd = datetime(2026, 11, 4, 7, 30)
    early_on_the_4th = datetime(2026, 11, 4, 8, 30)
    await add_activity(db_session, type="call", call_outcome="answered", created_by_id=p["john"], created_at=late_on_the_3rd)
    await add_activity(db_session, type="email", email_subject="Next steps", email_from="john@beacon.test", email_to="dana@acme.example",
                       contact_id=p["dana"], created_by_id=p["john"], created_at=early_on_the_4th)  # fmt: skip
    await db_session.commit()

    assert _titles(await _history(api, p, "john", "john", **{"from": "2026-11-03", "to": "2026-11-03"})) == ["Call · answered"]
    assert _titles(await _history(api, p, "john", "john", **{"from": "2026-11-04"})) == ["Next steps"]
    assert _titles(await _history(api, p, "john", "john", kind="email")) == ["Next steps"]
    # "Today" and "Last 3 days" are the workspace's days, worked out by the server.
    await add_activity(db_session, type="note", content="Just now", created_by_id=p["john"])
    await db_session.commit()
    today = _titles(await _history(api, p, "john", "john", last_days=1))
    assert today[0] == "Note" and "Call · answered" not in today  # the call was on 3 Nov, Pacific
    assert _titles(await _history(api, p, "john", "john", kind="meeting")) == []
    assert (await _history(api, p, "john", "john", **{"from": "2026-11-04", "to": "2026-11-03"})).status_code == 422


async def test_a_rep_reads_only_their_own_and_an_admin_reads_anyones(api, db_session):
    p = await _people(db_session)
    await db_session.commit()
    assert (await _history(api, p, "bhavya", "john")).status_code == 403
    assert (await _history(api, p, "bhavya", "bhavya")).status_code == 200
    assert (await _history(api, p, "annie", "john")).status_code == 200
    reps = await api.get("/api/v2/timeline/reps", headers=bearer(token_for(p["annie"], "admin")))
    assert reps.status_code == 200 and {"John", "Bhavya"} <= {rep["name"] for rep in reps.json()}
    assert (await api.get("/api/v2/timeline/reps", headers=bearer(token_for(p["john"], "ae")))).status_code == 403


async def test_an_admin_sees_a_reps_private_mail_and_calendar_only_where_the_rule_allows(api, db_session):
    p = await _people(db_session)
    synced = {"type": "email", "source": "personal_email_sync", "created_by_id": p["john"], "email_to": "john@beacon.test",
              "metadata": {"synced_by_user_id": str(p["john"]), "synced_by_email": "john@beacon.test"}}  # fmt: skip
    await add_activity(db_session, contact_id=p["dana"], email_subject="Pilot dates", email_from="dana@acme.example", **synced)
    await add_activity(db_session, email_subject="Soren investments", email_from="partner@vc.example", **synced)
    await add_activity(db_session, type="note", content="Logged by hand", created_by_id=p["john"], contact_id=p["dana"])
    now = utc_now_naive()
    await insert_row(db_session, "meetings", title="Dentist", owner_user_id=p["john"], synced_by_user_id=p["john"], external_source="google_calendar",
                     attendees=[{"email": "john@beacon.test"}], scheduled_at=now, status="scheduled", manually_linked=False, created_at=now, updated_at=now)  # fmt: skip
    await db_session.commit()

    his = _titles(await _history(api, p, "john", "john"))
    assert {"Pilot dates", "Soren investments", "Note", "Dentist"} <= set(his)
    admins = _titles(await _history(api, p, "annie", "john"))
    assert "Pilot dates" in admins and "Note" in admins
    assert "Soren investments" not in admins and "Dentist" not in admins
    assert _titles(await _history(api, p, "annie", "john", q="Soren")) == [] and _titles(await _history(api, p, "john", "john", q="Soren")) == ["Soren investments"]


async def test_search_and_account_answer_did_i_send_this_person_a_request(api, db_session):
    p = await _people(db_session)
    other = await make_account(db_session, name="Globex", domain="globex.example")
    sam = await make_prospect(db_session, other, first_name="Sam", last_name="Lowe", email="sam@globex.example")
    mine = {"created_by_id": p["john"]}
    await add_activity(db_session, type="linkedin_connection_request", contact_id=p["dana"], content="Hi Dana, let's connect", **mine)
    await add_activity(db_session, type="email", contact_id=sam, email_subject="Pricing", email_to="sam@globex.example", **mine)
    await add_activity(db_session, type="email", contact_id=sam, email_subject="100%_sure", email_to="sam@globex.example", **mine)
    await add_activity(db_session, type="note", contact_id=sam, content="Dana mentioned them", **mine)
    await db_session.commit()

    assert _titles(await _history(api, p, "john", "john", q="dana ace")) == []  # no such person
    assert set(_titles(await _history(api, p, "john", "john", q="Dana"))) == {"Linkedin connection request", "Note"}  # her name, and a note naming her
    assert _titles(await _history(api, p, "john", "john", q="globex", kind="email")) == ["100%_sure", "Pricing"]
    assert _titles(await _history(api, p, "john", "john", q="%_")) == ["100%_sure"]  # typed literally
    assert _titles(await _history(api, p, "john", "john", account_id=str(p["account"]))) == ["Linkedin connection request"]
    assert set(_titles(await _history(api, p, "john", "john", account_id=str(other)))) == {"Pricing", "100%_sure", "Note"}


async def test_the_reps_index_is_093s_alone(db_session):
    """Production already had (created_by_id, created_at DESC) as 093's index; 303 adds only the Aircall one."""
    rows = (await db_session.execute(text(
        "SELECT indexname FROM pg_indexes WHERE tablename = 'activities' AND indexdef ILIKE '%(created_by_id, created_at DESC)%'"
    ))).scalars().all()  # fmt: skip
    assert rows == ["ix_activities_created_by_created"]
    assert (await db_session.execute(text("SELECT count(*) FROM pg_indexes WHERE indexname = 'ix_activities_aircall_agent_created_at'"))).scalar_one() == 1


async def test_history_stops_at_now_so_a_recurring_meetings_next_instances_stay_off(api, db_session):
    p = await _people(db_session)
    now = utc_now_naive()
    meeting = {"company_id": p["account"], "owner_user_id": p["john"], "attendees": [{"email": "dana@acme.example"}], "status": "scheduled", "manually_linked": False}
    await insert_row(db_session, "meetings", title="Daily syncup", scheduled_at=now - timedelta(hours=1), created_at=now, updated_at=now, **meeting)
    await insert_row(db_session, "meetings", title="Daily syncup tomorrow", scheduled_at=now + timedelta(days=1), created_at=now, updated_at=now, **meeting)
    await insert_row(db_session, "meetings", title="Next month's syncup", scheduled_at=now + timedelta(days=30), created_at=now, updated_at=now, **meeting)
    await add_activity(db_session, type="note", content="Dated ahead by a bad import", created_by_id=p["john"], created_at=now + timedelta(days=2))
    await db_session.commit()
    # last_days is counted in whole days, so two keeps the meeting an hour ago in view whatever time of day the test runs.
    for params in ({}, {"last_days": 2}, {"q": "syncup"}, {"to": (now + timedelta(days=40)).date().isoformat()}):
        assert _titles(await _history(api, p, "john", "john", **params)) == ["Daily syncup"], params


async def test_a_search_finds_its_words_before_it_checks_privacy(api, db_session, monkeypatch):
    """Data's EXPLAIN on 5 Nov: checking privacy on all of a rep's activities before the words took 6.5 s to find 2. The
    words now go first, and privacy is checked on the matches alone."""
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.ext.asyncio import AsyncSession

    p = await _people(db_session)
    for index in range(5):
        await add_activity(db_session, type="call", call_outcome="answered", created_by_id=p["john"], contact_id=p["dana"], content=f"Call {index}")
    await add_activity(db_session, type="note", content="Pricing for Globex", created_by_id=p["john"])
    await db_session.commit()
    real, sent = AsyncSession.execute, []

    async def spy(self, statement, *args, **kwargs):
        sent.append(str(statement.compile(dialect=postgresql.dialect())))
        return await real(self, statement, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "execute", spy)
    assert _titles(await _history(api, p, "annie", "john", q="globex")) == ["Note"]
    words = [sql for sql in sent if "ILIKE" in sql and "FROM activities" in sql]
    assert len(words) == 1 and "privacy_person" not in words[0]  # the words alone, no privacy check
    feed = next(sql for sql in sent if "privacy_person" in sql and "FROM activities" in sql)
    assert "ILIKE" not in feed and "activities.id IN" in feed  # privacy on the matches only
    assert _titles(await _history(api, p, "annie", "john", q="g")) != []  # one letter isn't a search
    seen, cursor = [], None
    while True:  # a search pages like the rest, every match once
        page = (await _history(api, p, "annie", "john", q="call ", limit=2, **({"cursor": cursor} if cursor else {}))).json()
        seen += [item["body"] for item in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    assert seen == [f"Call {index}" for index in reversed(range(5))]
