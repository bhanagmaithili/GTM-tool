"""Prospects: the list's visibility rules, counts, editing in place and history."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


async def _ids(api, token, query=""):
    body = (await api.get(f"/api/v2/prospects?limit=200{query}", headers=bearer(token))).json()
    return {item["id"] for item in body["items"]}, body["total"]


async def test_the_list_leaves_out_noise_parked_accounts_and_marketing(api, db_session):
    rep = await make_user(db_session, role="sdr")
    token = token_for(rep, "sdr")
    live = await make_account(db_session, name="Live")
    parked = await make_account(db_session, name="Parked", account_status="not_a_fit")
    marketing = await make_account(db_session, name="Inbound", lead_origin="marketing")
    keep = await make_prospect(db_session, live, title="VP Implementation")
    mailbox = await make_prospect(db_session, live, email="support@live.example")
    added_by_hand = await make_prospect(db_session, live, email="info@live.example", enrichment_data={"source": "manual_prospect"})
    of_parked = await make_prospect(db_session, parked)
    of_marketing = await make_prospect(db_session, marketing)

    ids, _ = await _ids(api, token)
    assert {str(keep), str(added_by_hand)} <= ids
    assert not {str(mailbox), str(of_parked), str(of_marketing)} & ids
    assert str(of_parked) in (await _ids(api, token, "&account_status=not_a_fit"))[0]
    assert str(of_marketing) in (await _ids(api, token, "&origin=marketing"))[0]
    # An account's own page shows every one of its prospects.
    assert str(mailbox) in (await _ids(api, token, f"&account_id={live}"))[0]


async def test_search_is_global_even_on_my_prospects(api, db_session):
    rep = await make_user(db_session, role="sdr")
    token = token_for(rep, "sdr")
    account = await make_account(db_session)
    mine = await make_prospect(db_session, account, first_name="Mina", sdr_id=rep)
    theirs = await make_prospect(db_session, account, first_name="Zelda", last_name="Quorum")

    mine_only, _ = await _ids(api, token, "&mine=true")
    assert str(mine) in mine_only and str(theirs) not in mine_only
    assert str(theirs) in (await _ids(api, token, "&mine=true&q=zelda quorum"))[0]


async def test_counts_cover_the_filtered_population_in_the_reps_time_zone(api, db_session):
    rep = await make_user(db_session, role="ae")
    token = token_for(rep)
    account = await make_account(db_session, name="Counted")
    now = datetime.now(UTC).replace(tzinfo=None)
    await make_prospect(db_session, account, next_followup_at=now + timedelta(minutes=5))
    await make_prospect(db_session, account, next_followup_at=now - timedelta(days=3))
    called = await make_prospect(db_session, account, email=None)
    for _ in range(3):
        await db_session.execute(
            text("INSERT INTO activities (id, type, contact_id) VALUES (gen_random_uuid(), 'call', :c)"),
            {"c": called},
        )

    summary = (await api.get(f"/api/v2/prospects/summary?account_id={account}&tz=UTC", headers=bearer(token))).json()

    assert summary["total"] == 3
    assert summary["overdue"] == 1 and summary["called_3_plus"] == 1 and summary["never_called"] == 2
    assert summary["missing_email"] == 1


async def test_owners_edit_in_place_and_titles_and_phones_rederive(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    other = await make_user(db_session, role="ae")
    account = await make_account(db_session, headquarters="Austin, TX, United States")
    prospect = await make_prospect(db_session, account, sdr_id=sdr)

    refused = await api.patch(f"/api/v2/prospects/{prospect}", json={"version": 1, "title": "CFO"}, headers=bearer(token_for(other)))
    assert refused.status_code == 403

    saved = await api.patch(
        f"/api/v2/prospects/{prospect}",
        json={"version": 1, "title": "Chief Financial Officer", "phone": "+44 20 7946 0000", "linkedin_url": "linkedin.com/in/pat"},
        headers=bearer(token_for(sdr, "sdr")),
    )
    body = saved.json()
    assert saved.status_code == 200, body
    assert body["persona"] == "economic_buyer"  # the title re-ran the persona
    assert body["timezone"] == "Europe/London"  # the new phone re-inferred the zone
    assert body["linkedin_url"] == "https://linkedin.com/in/pat"
    assert body["provenance"]["title"]["source"] == "manual"
    assert body["version"] == 2, body["version"]

    stale = await api.patch(f"/api/v2/prospects/{prospect}", json={"version": 1, "title": "COO"}, headers=bearer(token_for(sdr, "sdr")))
    assert stale.status_code == 409


async def test_edits_are_validated(api, db_session):
    admin = await make_user(db_session, role="admin")
    token = token_for(admin, "admin")
    account = await make_account(db_session)
    prospect = await make_prospect(db_session, account)
    await make_prospect(db_session, account, email="taken@acme.example")

    for patch, message in (
        ({"first_name": " "}, "first name"),
        ({"email": "Taken@acme.example"}, "already has this email"),
        ({"email": "not-an-email"}, "email address"),
        ({"linkedin_url": "https://example.com/pat"}, "linkedin.com"),
        ({"timezone": "Mars/Base"}, "time zone"),
    ):
        response = await api.patch(f"/api/v2/prospects/{prospect}", json={"version": 1, **patch}, headers=bearer(token))
        assert response.status_code == 422, patch
        assert message in response.json()["detail"], patch


async def test_history_names_who_changed_what(api, db_session):
    admin = await make_user(db_session, role="admin", name="Ada Admin")
    sdr = await make_user(db_session, role="sdr", name="Sam Sdr")
    account = await make_account(db_session)
    prospect = await make_prospect(db_session, account)
    token = token_for(admin, "admin")
    await api.patch(f"/api/v2/prospects/{prospect}", json={"version": 1, "title": "Head of PS"}, headers=bearer(token))
    await db_session.execute(text("SELECT set_config('gtm.actor_id', :a, true)"), {"a": str(admin)})
    await db_session.execute(
        text("UPDATE contacts SET sdr_id = :s, account_status = 'reach_out_later', account_status_reason = 'Budget in Q1' WHERE id = :id"),
        {"s": sdr, "id": prospect},
    )

    history = (await api.get(f"/api/v2/prospects/{prospect}/history", headers=bearer(token))).json()

    status = next(entry for entry in history if entry["kind"] == "status")
    assert status["reason"] == "Budget in Q1" and status["actor"]["name"] == "Ada Admin"
    owners = next(entry for entry in history if "sdr_id" in entry["changes"])
    assert owners["changes"]["sdr_id"]["to"] == "Sam Sdr"
    edit = next(entry for entry in history if "title" in entry["changes"])
    assert edit["actor"]["name"] == "Ada Admin" and edit["changes"]["title"]["to"] == "Head of PS"


async def test_the_record_carries_call_prep(api, db_session):
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session)
    prospect = await make_prospect(
        db_session,
        account,
        conversation_starter="Saw your Series B",
        talking_points=["Onboarding time", ""],
        enrichment_data={
            "notes_log": [
                {"message": "First call went well", "actor_name": "Sam", "at": "2026-10-01T10:00:00"},
                {"message": "  ", "actor_name": "Sam"},
                {"message": "Wants a demo in Q1", "actor_name": "Ana", "at": "2026-10-20T09:00:00"},
            ]
        },
    )

    body = (await api.get(f"/api/v2/prospects/{prospect}", headers=bearer(token_for(rep, "sdr")))).json()

    assert body["conversation_starter"] == "Saw your Series B" and body["talking_points"] == ["Onboarding time"]
    assert [note["body"] for note in body["notes"]] == ["Wants a demo in Q1", "First call went well"]
    assert body["notes"][0]["author"] == "Ana"


async def test_last_touch_comes_from_the_activity_log(api, db_session):
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session)
    stale = datetime(2026, 1, 5)
    prospect = await make_prospect(db_session, account, linkedin_last_at=stale, call_last_at=stale)
    touched = datetime(2026, 10, 20, 9, 30)
    for kind, at in (("linkedin", touched), ("comment", datetime(2026, 10, 25))):
        await db_session.execute(
            text("INSERT INTO activities (id, type, contact_id, created_at) VALUES (gen_random_uuid(), :t, :c, :at)"),
            {"t": kind, "c": prospect, "at": at},
        )

    body = (await api.get(f"/api/v2/prospects/{prospect}", headers=bearer(token_for(rep, "sdr")))).json()

    # A comment isn't a touch, and stale per-channel dates don't win over the log.
    assert body["last_touch_at"].startswith("2026-10-20T09:30")


async def test_searching_an_accounts_people_finds_them_by_name_or_title_and_stays_on_that_account(api, db_session):
    token = token_for(await make_user(db_session))
    here = await make_account(db_session, name="Here")
    elsewhere = await make_account(db_session, name="Elsewhere")
    buyer = await make_prospect(db_session, here, first_name="Jordan", last_name="Vale", title="VP Professional Services")
    await make_prospect(db_session, here, first_name="Riley", last_name="Lund", title="Implementation Manager")
    await make_prospect(db_session, elsewhere, first_name="Jordan", last_name="Ames", title="VP Professional Services")

    async def found(q: str) -> set[str]:
        return (await _ids(api, token, f"&account_id={here}&q={q}"))[0]

    assert await found("jordan") == {str(buyer)}
    assert await found("vp professional") == {str(buyer)}
    assert await found("nobody") == set()
