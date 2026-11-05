"""Mail and meetings clearly mapped to an account are the team's; anything else is private to the people on it (Rakesh, 4 Nov:
"If it is clearly mapped to a deal, that is still fine"; his worry is personal and investor mail). Clearly mapped is by
address, never a guess. Rakesh's mailbox isn't read at all. Nothing is deleted or rewritten.
"""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.alerts.replies import reply_alerts
from gtm.modules.context import service as context
from gtm.modules.mailboxes import privacy
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for

INVESTOR = "Soren investments"
ROLES = {"rakesh": "admin", "john": "ae", "bhavya": "sdr", "pravalika": "ae", "sam": "sdr", "annie": "admin"}


async def _people(db):
    p = {who: await make_user(db, role=role, email=f"{who}@beacon.test") for who, role in ROLES.items()}
    await db.execute(text("UPDATE unsynced_mailboxes SET user_ids = CAST(:ids AS jsonb) WHERE id = 1"), {"ids": json.dumps([str(p["rakesh"])])})
    p["account"] = await make_account(db, name="Acme", domain="acme.example", assigned_to_id=p["pravalika"], sdr_id=p["bhavya"])
    p["dana"] = await make_prospect(db, p["account"], first_name="Dana", email="dana@acme.example", sdr_id=p["bhavya"], assigned_to_id=p["pravalika"])
    p["deal"] = await make_deal(db, p["account"], name="Acme - Beacon", assigned_to_id=p["pravalika"], sdr_id=p["bhavya"])
    return p


def _johns(**extra) -> dict:
    return {"type": "email", "source": "personal_email_sync", "metadata": {"synced_by_user_id": extra.pop("by"), "synced_by_email": "john@beacon.test"}, **extra}


async def _sees(api, p, who: str, url: str, words: str) -> bool:
    response = await api.get(url, headers=bearer(token_for(p[who], ROLES[who])))
    assert response.status_code == 200, url
    return words in response.text


async def test_mapped_mail_is_the_teams_and_unmapped_mail_is_only_for_the_people_on_it(api, db_session):
    p = await _people(db_session)
    by = str(p["john"])
    # From Dana at Acme into John's mailbox: clearly the account's.
    await add_activity(db_session, contact_id=p["dana"], deal_id=p["deal"], email_subject="Pilot dates", content="Tuesday works.",
                       email_from="dana@acme.example", email_to="john@beacon.test", **_johns(by=by))  # fmt: skip
    # An investor's email filed on Dana by a guess: no one from Acme on it, so it's John's alone.
    await add_activity(db_session, contact_id=p["dana"], email_subject=INVESTOR, content="Our fund's numbers.", email_from="partner@vc.example",
                       email_to="john@beacon.test", **_johns(by=by))  # fmt: skip
    # An address on Acme's own domain, not a saved prospect: still the account's.
    await add_activity(db_session, deal_id=p["deal"], email_subject="Security review", content="Questionnaire attached.", email_from="it@acme.example",
                       email_to="john@beacon.test", **_johns(by=by))  # fmt: skip
    await db_session.commit()
    for url in (f"/api/v2/timeline/deals/{p['deal']}", f"/api/v2/deals/{p['deal']}/emails"):
        for who in ("john", "pravalika", "bhavya", "annie"):
            assert await _sees(api, p, who, url, "Pilot dates"), (who, url)
            assert await _sees(api, p, who, url, "Security review"), (who, url)
    for url in (f"/api/v2/timeline/accounts/{p['account']}", f"/api/v2/timeline/prospects/{p['dana']}"):
        assert await _sees(api, p, "john", url, INVESTOR)
        for who in ("pravalika", "bhavya", "annie"):  # the account's AE and SDR, and an admin: none of them were on it
            assert not await _sees(api, p, who, url, INVESTOR), (who, url)
        assert await _sees(api, p, "annie", url, "Pilot dates")
    assert (await db_session.execute(text("select count(*) from activities where deal_id = :d or contact_id = :c"), {"d": p["deal"], "c": p["dana"]})).scalar_one() == 3  # nothing deleted


async def test_a_meeting_with_the_accounts_people_is_shared_and_an_internal_one_is_for_its_attendees(api, db_session):
    p = await _people(db_session)
    at, now = utc_now_naive() + timedelta(days=1), utc_now_naive()
    common = {"scheduled_at": at, "company_id": p["account"], "deal_id": p["deal"], "status": "scheduled", "meeting_type": "discovery", "manually_linked": False,
              "created_at": now, "updated_at": now}  # fmt: skip
    demo = await insert_row(db_session, "meetings", title="Acme demo", attendees=[{"email": "dana@acme.example"}, {"email": "pravalika@beacon.test"}], **common)
    huddle = await insert_row(db_session, "meetings", title="Comp plan chat", attendees=[{"email": "bhavya@beacon.test"}, {"email": "sam@beacon.test"}], **common)
    await db_session.commit()

    async def record(who: str, meeting) -> int:
        return (await api.get(f"/api/v2/meetings/{meeting}", headers=bearer(token_for(p[who], ROLES[who])))).status_code

    for who in ("pravalika", "bhavya", "annie", "john"):
        assert await record(who, demo) == 200, who
    assert (await record("bhavya", huddle), await record("sam", huddle)) == (200, 200)
    assert (await record("pravalika", huddle), await record("annie", huddle)) == (404, 404)
    assert await _sees(api, p, "annie", f"/api/v2/timeline/deals/{p['deal']}", "Acme demo")
    team = "/api/v2/meetings?scope=team"
    assert await _sees(api, p, "sam", team, "Comp plan chat") and not await _sees(api, p, "annie", team, "Comp plan chat")
    assert await _sees(api, p, "annie", team, "Acme demo")


async def test_the_shared_ai_context_reads_only_mapped_mail(db_session):
    p = await _people(db_session)
    by = str(p["john"])
    await add_activity(db_session, contact_id=p["dana"], email_subject="Pilot dates", content="Tuesday works.", email_from="dana@acme.example", email_to="john@beacon.test", **_johns(by=by))
    # Filed on Dana by a guess, though she isn't on it.
    await add_activity(db_session, contact_id=p["dana"], email_subject=INVESTOR, content="Our fund's numbers.", email_from="partner@vc.example", email_to="john@beacon.test", **_johns(by=by))
    await db_session.commit()
    said = json.dumps(await context.for_contact(db_session, p["dana"], utc_now_naive()), default=str)
    assert "Pilot dates" in said and INVESTOR not in said and "fund" not in said


async def test_a_reply_goes_to_the_account_when_mapped_and_only_to_the_people_on_it_when_not(db_session):
    p = await _people(db_session)
    personal = await make_prospect(db_session, None, first_name="Lee", email="lee@personal.example")
    await db_session.commit()
    # Dana (Acme) answers into John's mailbox: the account's SDR hears, as before 342.
    told = await reply_alerts(db_session, contact_id=p["dana"], received_by=p["john"], key="m1", on_email=("dana@acme.example", "john@beacon.test"))
    assert [a.user_id for a in told] == [p["bhavya"]]
    # Someone at no account writes to John and Sam: Sam was on it, nobody else hears.
    told = await reply_alerts(db_session, contact_id=personal, received_by=p["john"], key="m2", on_email=("lee@personal.example", "john@beacon.test", "sam@beacon.test"))
    assert [a.user_id for a in told] == [p["sam"]]
    assert await reply_alerts(db_session, contact_id=p["dana"], received_by=p["rakesh"], key="m3", on_email=("dana@acme.example",)) == []  # not synced
    assert await privacy.is_unsynced(db_session, p["rakesh"]) and not await privacy.is_unsynced(db_session, p["john"])


async def test_old_reply_alerts_follow_the_same_rule_and_only_whole_addresses_count(api, db_session):
    p = await _people(db_session)
    an = await make_user(db_session, role="sdr", email="an@beacon.test")
    dan = await make_user(db_session, role="sdr", email="dan@beacon.test")
    by = str(p["john"])
    await add_activity(db_session, contact_id=p["dana"], email_message_id="<mapped@acme>", email_from="dana@acme.example", email_to="john@beacon.test", **_johns(by=by))
    await add_activity(db_session, email_message_id="<private@vc>", email_from="partner@vc.example", email_to="Dan <dan@beacon.test>, John <john@beacon.test>", **_johns(by=by))

    async def alert(user, key: str) -> str:
        return str(await insert_row(db_session, "notifications", user_id=user, type="reply_received", title="Replied", dedup_key=f"alert:reply:{key}", created_at=utc_now_naive()))

    mapped, theirs, not_on_it, near_miss = await alert(p["bhavya"], "<mapped@acme>"), await alert(dan, "<private@vc>"), await alert(p["bhavya"], "<private@vc>"), await alert(an, "<private@vc>")
    await db_session.commit()

    async def ids(user):
        return {i["id"] for i in (await api.get("/api/v2/inbox?box=action", headers=bearer(token_for(user, "sdr")))).json()["items"]}

    assert await ids(p["bhavya"]) == {mapped} and not_on_it
    assert await ids(dan) == {theirs}
    assert await ids(an) == set() and near_miss  # "an@" is inside "dan@", but isn't on it


async def test_an_address_on_one_of_the_accounts_other_domains_is_the_accounts_too(api, db_session):
    p = await _people(db_session)
    await db_session.execute(text("UPDATE companies SET additional_domains = CAST(:d AS jsonb) WHERE id = :id"), {"d": json.dumps(["acme-rebrand.example"]), "id": p["account"]})
    await add_activity(db_session, deal_id=p["deal"], email_subject="From the rebrand", content="New domain, same people.", email_from="ops@acme-rebrand.example",
                       email_to="john@beacon.test", **_johns(by=str(p["john"])))  # fmt: skip
    await db_session.commit()
    assert await _sees(api, p, "annie", f"/api/v2/timeline/accounts/{p['account']}", "From the rebrand")


async def test_an_email_logged_by_hand_and_a_meeting_filed_by_hand_are_the_teams(api, db_session):
    """No mailbox and no addresses, or no attendee list: a person put it on the record, so it isn't anyone's private mail or calendar."""
    p = await _people(db_session)
    await add_activity(db_session, deal_id=p["deal"], type="email", content="Proposal sent")
    now = utc_now_naive()
    await insert_row(db_session, "meetings", title="Logged demo", deal_id=p["deal"], scheduled_at=now, manually_linked=True, created_at=now, updated_at=now)
    await db_session.commit()
    deal = f"/api/v2/timeline/deals/{p['deal']}"
    assert await _sees(api, p, "annie", deal, "Proposal sent") and await _sees(api, p, "annie", deal, "Logged demo")


async def test_a_deals_stakeholder_maps_mail_to_the_deal_wherever_they_work(api, db_session):
    p = await _people(db_session)
    partner = await make_account(db_session, name="Partner Co", domain="partnerco.example")
    pat = await make_prospect(db_session, partner, first_name="Pat", email="pat@partnerco.example")
    await link_stakeholder(db_session, p["deal"], pat)
    await add_activity(db_session, deal_id=p["deal"], email_subject="Joint plan", content="Our side of the rollout.", email_from="pat@partnerco.example",
                       email_to="john@beacon.test", **_johns(by=str(p["john"])))  # fmt: skip
    await db_session.commit()
    assert await _sees(api, p, "annie", f"/api/v2/timeline/accounts/{p['account']}", "Joint plan")


async def test_a_calendar_slot_filed_by_its_title_stays_its_owners(api, db_session):
    """A Google calendar meeting with nobody listed, filed on a deal by its title, is someone's calendar, not the team's. One
    logged in the CRM, or brought by a notetaker, with no attendee list, still is."""
    p = await _people(db_session)
    now = utc_now_naive()
    base = {"deal_id": p["deal"], "scheduled_at": now, "manually_linked": False, "created_at": now, "updated_at": now, "attendees": []}
    slot = await insert_row(db_session, "meetings", title="Acme prep", external_source="google_calendar", synced_by_user_id=p["bhavya"], owner_user_id=p["bhavya"], **base)
    logged = await insert_row(db_session, "meetings", title="Logged by hand", **base)
    recorded = await insert_row(db_session, "meetings", title="Recorded call", external_source="tldv", **base)
    await db_session.commit()
    assert await privacy.mapped_meetings(db_session, [slot, logged, recorded]) == {logged, recorded}

    async def record(who: str, meeting) -> int:
        return (await api.get(f"/api/v2/meetings/{meeting}", headers=bearer(token_for(p[who], ROLES[who])))).status_code

    assert (await record("annie", slot), await record("annie", logged), await record("bhavya", slot)) == (404, 200, 200)
