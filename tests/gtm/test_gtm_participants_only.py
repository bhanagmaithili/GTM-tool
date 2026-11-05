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


async def test_what_a_not_synced_mailbox_or_calendar_brought_is_never_the_accounts(api, db_session):
    """Verify on 5 Nov: Rakesh's board thread, a finance thread with an adviser, and a held meeting from his calendar were
    readable in full by the prospect's AE, who wasn't on any of them. Synced before 352, they are private to the people on
    them whoever's address is on the thread. Mail from a mailbox that still syncs (John's) is shared as before."""
    p = await _people(db_session)
    now = utc_now_naive()
    rakesh = {"type": "email", "source": "personal_email_sync", "created_by_id": p["rakesh"], "contact_id": p["dana"], "deal_id": p["deal"],
              "metadata": {"synced_by_user_id": str(p["rakesh"]), "synced_by_email": "rakesh@beacon.test"}}  # fmt: skip
    await add_activity(db_session, email_subject="Board Meeting and AGM Documents", content="Papers attached.", email_from="dana@acme.example", email_to="rakesh@beacon.test", **rakesh)
    await add_activity(db_session, email_subject="Scope of Support finance", content="Fees.", email_from="adviser@knav.example", email_to="dana@acme.example, rakesh@beacon.test",
                       email_cc="annie@beacon.test", **rakesh)  # fmt: skip
    await add_activity(db_session, email_subject="IBS onboarding", content="Hello.", email_from="dana@acme.example", email_to="bhavya@beacon.test, rakesh@beacon.test", **rakesh)
    await add_activity(db_session, **{**rakesh, "metadata": {**rakesh["metadata"], "event_type": "reply_received"}}, email_subject="Re: Intro to the board", content="Yes.",
                       email_from="dana@acme.example", email_to="rakesh@beacon.test")  # fmt: skip
    await add_activity(db_session, email_subject="Pilot dates", content="Tuesday.", email_from="dana@acme.example", email_to="john@beacon.test", **_johns(by=str(p["john"]), contact_id=p["dana"], deal_id=p["deal"]))
    common = {"company_id": p["account"], "deal_id": p["deal"], "status": "completed", "meeting_type": "discovery", "manually_linked": False, "created_at": now, "updated_at": now,
              "scheduled_at": now - timedelta(hours=3), "attendees": [{"email": "dana@acme.example"}, {"email": "rakesh@beacon.test"}]}  # fmt: skip
    held = await insert_row(db_session, "meetings", title="Scope of Support held", external_source="google_calendar", synced_by_user_id=p["rakesh"], owner_user_id=p["rakesh"], **common)
    johns = await insert_row(db_session, "meetings", title="Acme kickoff", external_source="google_calendar", synced_by_user_id=p["john"], owner_user_id=p["john"], **common)
    await db_session.commit()

    async def reads(who: str) -> str:
        urls = [f"/api/v2/timeline/accounts/{p['account']}", f"/api/v2/timeline/prospects/{p['dana']}", f"/api/v2/timeline/deals/{p['deal']}", "/api/v2/meetings?scope=team",
                f"/api/v2/timeline/reps/{p['rakesh']}", "/api/v2/my-day?tz=UTC"]  # fmt: skip
        out = []
        for url in urls:
            response = await api.get(url, headers=bearer(token_for(p[who], ROLES[who])))
            out.append(response.text if response.status_code == 200 else "")
        return " ".join(out)

    private = ("Board Meeting and AGM Documents", "Scope of Support finance", "Re: Intro to the board", "Scope of Support held")
    for who in ("pravalika", "bhavya", "sam"):  # the prospect's AE and SDR, and a rep with no part in it
        said = await reads(who)
        assert not any(words in said for words in private), who
        assert "Pilot dates" in said and "Acme kickoff" in said, who  # John's mailbox and calendar are shared as before
    assert "IBS onboarding" in await reads("bhavya") and "IBS onboarding" not in await reads("pravalika")  # on it, or not
    assert "Scope of Support finance" in await reads("annie")  # copied on it
    assert (await api.get(f"/api/v2/meetings/{held}", headers=bearer(token_for(p["bhavya"], "sdr")))).status_code == 404
    assert (await api.get(f"/api/v2/meetings/{johns}", headers=bearer(token_for(p["bhavya"], "sdr")))).status_code == 200
    mine = await reads("rakesh")
    assert all(words in mine for words in private[:3]) and "Scope of Support held" in mine  # his own, on his own history
    assert len(await privacy.mapped_emails(db_session, [i for (i,) in (await db_session.execute(text("select id from activities where email_subject like 'Board%'"))).all()])) == 0


async def test_first_meetings_leave_out_a_not_synced_persons_calendar(db_session):
    """The plan's first-meeting list, My day and the alerts read it: a held meeting off Rakesh's calendar is no one's first meeting."""
    from datetime import UTC, datetime

    from gtm.modules.plan import first_meetings
    from gtm.modules.plan.schemas import PlanSettings

    p = await _people(db_session)
    now = utc_now_naive()
    common = {"company_id": p["account"], "deal_id": p["deal"], "status": "completed", "meeting_type": "discovery", "manually_linked": False, "created_at": now, "updated_at": now,
              "scheduled_at": now - timedelta(hours=2), "attendees": [{"email": "dana@acme.example"}], "external_source": "google_calendar"}  # fmt: skip
    mine = await insert_row(db_session, "meetings", title="Rakesh and Dana", synced_by_user_id=p["rakesh"], owner_user_id=p["rakesh"], **common)
    theirs = await insert_row(db_session, "meetings", title="Pravalika and Dana", synced_by_user_id=p["pravalika"], owner_user_id=p["pravalika"], **common)
    await db_session.commit()
    ctx = first_meetings.Context(settings=PlanSettings(), tz=UTC, today=datetime.now(UTC).date())
    found = {m.meeting_id for m in await first_meetings.load(db_session, ctx, now - timedelta(days=2))}
    assert theirs in found and mine not in found


async def test_counts_previews_who_knows_them_and_the_outreach_tab_follow_the_same_rule(api, db_session):
    """Verify on 5 Nov, as the prospect's SDR: "Rakesh Vaddadi 50" under Who knows them, 16 from us and 37 from them, an email
    preview, and Abhishek's Outreach tab all still carried the hidden mail. What's private counts for no one and says nothing."""
    p = await _people(db_session)
    now = utc_now_naive()
    for hours in range(1, 6):
        await add_activity(db_session, type="email", source="personal_email_sync", created_by_id=p["rakesh"], contact_id=p["dana"], deal_id=p["deal"], email_subject=f"Board thread {hours}",
                           content="requests revised attendance registers", email_from="dana@acme.example", email_to="rakesh@beacon.test", created_at=now - timedelta(hours=hours),
                           metadata={"synced_by_user_id": str(p["rakesh"])})  # fmt: skip
    await add_activity(db_session, contact_id=p["dana"], deal_id=p["deal"], email_subject="Pilot dates", content="Tuesday works.", email_from="dana@acme.example", email_to="john@beacon.test",
                       created_at=now - timedelta(hours=8), **_johns(by=str(p["john"])))  # fmt: skip
    await insert_row(db_session, "meetings", title="Scope of Support held", company_id=p["account"], deal_id=p["deal"], status="completed", scheduled_at=now - timedelta(hours=3), manually_linked=False,
                     created_at=now, updated_at=now, attendees=[{"email": "dana@acme.example"}, {"email": "rakesh@beacon.test"}], external_source="google_calendar",
                     synced_by_user_id=p["rakesh"], owner_user_id=p["rakesh"])  # fmt: skip
    await db_session.commit()

    async def get(url: str, who: str = "bhavya") -> str:
        response = await api.get(url, headers=bearer(token_for(p[who], ROLES[who])))
        assert response.status_code == 200, url
        return response.text

    pages = [f"/api/v2/accounts/{p['account']}/engagement", f"/api/v2/prospects/{p['dana']}/engagement", f"/api/v2/deals/{p['deal']}/engagement",
             f"/api/v2/campaign-timeline?prospect_id={p['dana']}", f"/api/v2/campaign-timeline?account_id={p['account']}"]  # fmt: skip
    said = " ".join([await get(url) for url in pages])
    assert "Rakesh" not in said and "Board thread" not in said and "attendance registers" not in said and "Scope of Support" not in said
    assert "Pilot dates" in said or "Tuesday" in said or '"rep_touches"' in said  # John's shared mail still counts and shows
    mine = " ".join([await get(url, "rakesh") for url in pages[:1]])
    assert "Rakesh" not in mine  # his own mail counts for no one's engagement, his included: nothing of it was read


async def test_the_meeting_cards_and_the_outreach_counts_follow_the_same_rule(api, db_session):
    """Verify on rev 375: Ruchita's Activity card still showed Rakesh's held meeting with its attendees and an Open link, and
    Abhishek's Outreach counts line still said 18 emails, 3 replies."""
    p = await _people(db_session)
    now = utc_now_naive()
    for hours in (1, 2, 3):
        await add_activity(db_session, type="email", source="personal_email_sync", created_by_id=p["rakesh"], contact_id=p["dana"], deal_id=p["deal"], email_subject=f"Board thread {hours}",
                           email_from="dana@acme.example", email_to="rakesh@beacon.test", created_at=now - timedelta(hours=hours), metadata={"synced_by_user_id": str(p["rakesh"])})  # fmt: skip
    await add_activity(db_session, type="email", source="personal_email_sync", created_by_id=p["rakesh"], contact_id=p["dana"], deal_id=p["deal"], email_subject="Re: board",
                       email_from="dana@acme.example", email_to="rakesh@beacon.test", created_at=now - timedelta(hours=4),
                       metadata={"synced_by_user_id": str(p["rakesh"]), "event_type": "reply_received"})  # fmt: skip
    await add_activity(db_session, contact_id=p["dana"], deal_id=p["deal"], email_subject="Pilot dates", email_from="john@beacon.test", email_to="dana@acme.example", created_at=now - timedelta(hours=5),
                       **_johns(by=str(p["john"])))  # fmt: skip
    common = {"company_id": p["account"], "deal_id": p["deal"], "status": "completed", "meeting_type": "discovery", "manually_linked": False, "created_at": now, "updated_at": now,
              "scheduled_at": now - timedelta(hours=3), "attendees": [{"email": "dana@acme.example", "contact_id": str(p["dana"])}, {"email": "rakesh@beacon.test"}], "external_source": "google_calendar"}  # fmt: skip
    await insert_row(db_session, "meetings", title="Scope of Support held", synced_by_user_id=p["rakesh"], owner_user_id=p["rakesh"], **common)
    await insert_row(db_session, "meetings", title="Acme kickoff", synced_by_user_id=p["john"], owner_user_id=p["john"], **common)
    await db_session.commit()

    async def get(url: str, who: str) -> dict | list:
        response = await api.get(url, headers=bearer(token_for(p[who], ROLES[who])))
        assert response.status_code == 200, url
        return response.json()

    for who in ("pravalika", "bhavya", "sam"):
        for url in (f"/api/v2/prospects/{p['dana']}/meetings", f"/api/v2/accounts/{p['account']}/meetings", f"/api/v2/deals/{p['deal']}/meetings"):
            said = str(await get(url, who))
            assert "Scope of Support" not in said and "Acme kickoff" in said, (who, url)  # the card shows John's, never Rakesh's
        counts = (await get(f"/api/v2/sequences/prospects/{p['dana']}", who))["engagement"]
        assert (counts["emails_sent"], counts["replies"]) == (1, 0), who  # his four mails, one of them a reply, count for no one
    assert "Scope of Support" in str(await get(f"/api/v2/prospects/{p['dana']}/meetings", "rakesh"))  # and he's on his own


async def test_the_whats_new_note_says_the_cards_and_counts_follow_the_rule_once(db_session):
    notes = (await db_session.execute(text("SELECT notes_by_persona FROM release WHERE version = 'v4.47-private'"))).scalar_one()
    for who in ("ae", "sdr", "admin", "annie", "partner"):
        assert notes[who].count("meeting cards") == 1 and "Outreach counts" in notes[who], who


async def test_someone_whose_mailbox_is_kept_private_is_never_told_it_needs_them(api, db_session):
    p = await _people(db_session)
    for who in ("rakesh", "john"):  # both mailboxes' sign-in has expired; only one is left unsynced on purpose
        await db_session.execute(text(
            "INSERT INTO user_email_connections (id, user_id, email_address, token_data, last_sync_epoch, backfill_completed, last_error, is_active, connected_at, updated_at) "
            "VALUES (gen_random_uuid(), :u, :a, '{}'::jsonb, 1, true, 'invalid_grant: Token has been expired or revoked.', false, now() - interval '30 days', now())"
        ), {"u": p[who], "a": f"{who}@beacon.test"})  # fmt: skip
    await db_session.commit()
    mine = {who: (await api.get("/api/v2/mailboxes/me", headers=bearer(token_for(p[who], ROLES[who])))).json() for who in ("rakesh", "john")}
    assert (mine["rakesh"]["kept_private"], mine["rakesh"]["state"]) == (True, "ok")  # his choice, not a fault
    assert (mine["john"]["kept_private"], mine["john"]["state"]) == (False, "attention")  # a real failure still says so
