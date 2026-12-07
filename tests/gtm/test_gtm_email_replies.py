"""Email replies: a reply is kept once and sorted, bounces and automatic replies are logged, a real reply that needs a decision goes to the owner's list, Make a lead scores the person (an SDR or AE thread makes a Sales-sourced lead the Overview keeps out of the MQL total),
a reason is required to say it is not a lead, and a problem keeping a reply never stops the sync."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select

from gtm.modules.demand_overview import service as overview
from gtm.modules.email_replies import classify, hook, service
from gtm.modules.email_replies.models import EmailReplyRecord as Reply
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from tests.gtm.factories import bearer, make_prospect, make_user, token_for
from tests.gtm.test_gtm_lead_scoring import _lead
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/email-replies"
NOW = datetime.utcnow()


async def _keep(session, owner, text, *, message_id=None, sender="vp@acme.com", subject="Re: Intro", headers=None, kind="sdr", bounce=False, at=None):
    return await service.record(session, mailbox_kind=kind, owner_id=owner, message_id=message_id or str(uuid.uuid4()), thread_id="t1", sender=sender, subject=subject, answered_subject="Intro", headers=headers or {}, text=text, received_at=at or NOW, now=NOW, is_bounce_report=bounce)


async def test_a_reply_is_kept_once_and_each_kind_is_logged_or_sent_to_the_owner(db_session):
    owner = await make_user(db_session, role="sdr")
    lead = await _lead(db_session, company="Replyco")
    lead.email = "vp@acme.com"
    await db_session.flush()
    hard = await _keep(db_session, owner, "550 5.1.1 user unknown", sender="vp@acme.com", subject="Undeliverable", bounce=True)
    assert (hard.verdict, hard.kind, hard.state) == ("bounce", "hard_bounce", "placed")
    assert await _keep(db_session, owner, "550 5.1.1 user unknown", message_id=hard.message_id) is None  # the same message never makes a second row
    ooo = await _keep(db_session, owner, "I am out of the office until 8 Dec.", subject="Out of office")
    assert (ooo.verdict, ooo.kind, str(ooo.away_until)[:7], ooo.state) == ("auto", "ooo", "2026-12", "placed")
    meeting = await _keep(db_session, owner, "Sure, does Thursday work?\n\nOn Mon Alex wrote:\n> hi")
    assert (meeting.verdict, meeting.label, meeting.state, meeting.body) == ("real", "meeting", "to_sort", "Sure, does Thursday work?") and meeting.confidence < classify.AUTO_THRESHOLD  # a guess never makes a lead by itself
    gone = await _keep(db_session, owner, "Please remove me from your list.")
    assert (gone.label, gone.state) == ("remove", "placed")
    no = await _keep(db_session, owner, "Not a priority for us.")
    assert no.state == "placed" and "-50" in no.note
    kinds = [e.kind for e in (await db_session.scalars(select(Event).where(Event.lead_id == lead.id))).all()]
    assert sorted(kinds) == ["not_interested", "unsubscribe"]  # logged on the person's lead, where the score reads them


async def test_three_soft_bounces_in_thirty_days_count_as_a_hard_one(db_session):
    owner = await make_user(db_session, role="sdr")
    rows = [await _keep(db_session, owner, "452 4.2.2 over quota", sender="slow@acme.com", subject="Delayed", bounce=True, at=NOW - timedelta(days=d)) for d in (20, 10, 1)]
    assert [r.kind for r in rows] == ["soft_bounce", "soft_bounce", "hard_bounce"] and "3 soft bounces" in rows[-1].note


async def test_an_ai_label_at_85_or_more_makes_the_lead_by_itself_and_a_lower_one_waits_for_the_owner(db_session):
    owner = await make_user(db_session, role="sdr")
    await make_prospect(db_session, None, email="vp@acme.com", first_name="Pat", last_name="Roy")
    try:
        classify.LABELLER = lambda text: classify.Label("meeting", 92, "Does Thursday work?")
        made = await _keep(db_session, owner, "Does Thursday work?", sender="vp@acme.com")
        assert (made.state, made.labelled_by) == ("lead_made", "ai") and made.lead_id
        classify.LABELLER = lambda text: classify.Label("interested", 70, "Sounds ok")
        waits = await _keep(db_session, owner, "Sounds ok", sender="other@acme.com")
        assert waits.state == "to_sort"
    finally:
        classify.LABELLER = None
    lead = await db_session.get(Lead, made.lead_id)
    assert (lead.first_name, lead.last_name, lead.attribution["touch_channel"], lead.attribution["sourced_by"]) == ("Pat", "Roy", "SDR email", "sales")


async def test_the_owner_sorts_their_own_list_makes_a_lead_or_says_why_it_is_not_one_and_a_stranger_cannot(api, db_session):
    owner_id = await make_user(db_session, role="sdr", name="Sam SDR")
    owner = bearer(token_for(owner_id, "sdr"))
    stranger = bearer(token_for(await make_user(db_session, role="sdr"), "sdr"))
    _, mkt = await _person(db_session, "marketing", name="Harika")
    first = await _keep(db_session, owner_id, "Sure, does Thursday work?", sender="new@beta.com", kind="mass")
    second = await _keep(db_session, owner_id, "What does pricing look like?", sender="ask@beta.com", at=NOW + timedelta(seconds=5))
    await db_session.commit()
    mine = (await api.get(BASE, headers=owner)).json()
    assert [i["from_email"] for i in mine["items"]] == ["ask@beta.com", "new@beta.com"] and mine["to_sort_mine"] == 2 and mine["to_sort_all"] is None and mine["items"][0]["mine"] is True
    assert (await api.get(BASE, headers=stranger)).json()["items"] == []  # an owner sees only their own
    assert (await api.get(BASE, params={"scope": "all"}, headers=stranger)).json()["items"] == []
    assert len((await api.get(BASE, params={"scope": "all"}, headers={**mkt})).json()["items"]) == 2 and (await api.get(BASE, headers=mkt)).json()["to_sort_all"] == 2
    assert (await api.post(f"{BASE}/{first.id}/make-lead", headers=stranger)).status_code == 403
    assert (await api.post(f"{BASE}/{second.id}/not-lead", json={"reason": "  "}, headers=owner)).status_code == 422  # a reason is required
    done = (await api.post(f"{BASE}/{second.id}/not-lead", json={"reason": "Asking a vendor question"}, headers=owner)).json()
    assert done["state"] == "not_lead" and done["reason"] == "Asking a vendor question"
    made = (await api.post(f"{BASE}/{first.id}/make-lead", headers=owner)).json()
    assert made["state"] == "lead_made" and made["lead_id"]
    assert (await api.post(f"{BASE}/{first.id}/make-lead", headers=owner)).status_code == 409  # one reply never makes two leads
    lead = await db_session.get(Lead, uuid.UUID(made["lead_id"]))
    assert lead.attribution["touch_channel"] == "Mass email" and lead.attribution["sourced_by"] == "marketing" and lead.attribution["touch_group"] == "Email"
    assert (await api.get(BASE, headers=owner)).json()["items"] == []


async def test_changing_a_label_is_counted_as_a_correction_and_moves_the_reply_in_or_out_of_the_list(api, db_session):
    owner_id = await make_user(db_session, role="sdr")
    owner = bearer(token_for(owner_id, "sdr"))
    row = await _keep(db_session, owner_id, "Reach out in Q2.")
    assert row.state == "placed" and row.label == "not_now"
    await db_session.commit()
    changed = (await api.put(f"{BASE}/{row.id}/label", json={"label": "interested"}, headers=owner)).json()
    assert (changed["label"], changed["labelled_by"], changed["state"]) == ("interested", "person", "to_sort")
    listed = (await api.get(BASE, headers=owner)).json()
    assert (listed["labels_changed"], listed["labelled"]) == (1, 1)
    assert (await api.put(f"{BASE}/{row.id}/label", json={"label": "banana"}, headers=owner)).status_code == 422


async def test_a_sales_sourced_lead_never_counts_as_an_mql_and_a_failure_keeping_a_reply_never_reaches_the_sync(db_session):
    owner = await make_user(db_session, role="sdr")
    lead = await _lead(db_session, company="Salesco")
    lead.attribution = {"touch_channel": "SDR email", "touch_group": "Email", "sourced_by": "sales"}
    lead.received_at = datetime.utcnow() - timedelta(days=2)
    await db_session.flush()
    from gtm.modules.lead_scoring import service as scoring  # noqa: PLC0415

    score = await scoring.score_lead(db_session, lead, NOW)
    assert score.ready_at is not None  # scored as Ready or Hot like anyone
    assert "mql" not in overview.stages_of(lead, score, None, True)  # but reported apart from the marketing MQL total
    lead.attribution = {"touch_channel": "Mass email", "touch_group": "Email", "sourced_by": "marketing"}
    assert "mql" in overview.stages_of(lead, score, None, True)

    class Broken:
        user_id = owner

        def __getattr__(self, name):
            raise RuntimeError("boom")

    await hook.keep(db_session, Broken(), object(), draft=None, sender="x@y.com", now=NOW)  # swallowed: nothing raised
    assert (await db_session.scalars(select(Reply))).all() == []


# ---- Brevo's webhook for mass emails ----
from gtm.modules.email_replies import brevo  # noqa: E402

EVENTS = "/api/v2/email-events"


async def test_brevo_events_need_the_secret_token_and_are_logged_on_the_lead_once_with_a_privacy_proxy_open_never_scored(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    lead = await _lead(db_session, company="Mailco", title="Marketing Manager", lead_type="other", employees=20, arr=None)
    lead.email = "pat@mailco.com"
    await db_session.commit()
    batch = [
        {"event": "opened", "email": "Pat@Mailco.com", "message-id": "<m1>", "date": "2026-12-03T09:00:00Z"},
        {"event": "proxy_open", "email": "pat@mailco.com", "message-id": "<m1>", "date": "2026-12-03T09:01:00Z"},
        {"event": "click", "email": "pat@mailco.com", "message-id": "<m1>"},
        {"event": "unsubscribed", "email": "pat@mailco.com", "message-id": "<m1>"},
        {"event": "delivered", "email": "pat@mailco.com"},
        {"event": "opened", "email": "nobody@nowhere.com", "message-id": "<m2>"},
        {"event": "soft_bounce", "email": "pat@mailco.com", "message-id": "<m3>", "reason": "mailbox busy"},
    ]
    assert (await api.post(f"{EVENTS}/brevo", json=batch)).status_code == 401  # no token made yet: off
    assert (await api.post(f"{EVENTS}/brevo/token", headers=bearer(token_for(await make_user(db_session, role="sdr"), "sdr")))).status_code == 403
    made = (await api.post(f"{EVENTS}/brevo/token", headers=h)).json()
    assert len(made["token"]) > 30 and made["path"] == "/api/v2/email-events/brevo"
    assert (await api.post(f"{EVENTS}/brevo", params={"token": "wrong"}, json=batch)).status_code == 401
    first = (await api.post(f"{EVENTS}/brevo", params={"token": made["token"]}, json=batch)).json()
    assert first == {"logged": 4, "bounced": 1, "ignored": 2}  # open, proxy open, click, unsubscribe; one soft bounce; a delivered event and a stranger are ignored
    assert (await api.post(f"{EVENTS}/brevo", params={"token": made["token"]}, json=batch)).json() == {"logged": 0, "bounced": 0, "ignored": 7}  # sent again: nothing changes
    kinds = sorted(e.kind for e in (await db_session.scalars(select(Event).where(Event.lead_id == lead.id))).all())
    assert kinds == ["email_click", "email_open", "email_open", "unsubscribe"]
    from gtm.modules.lead_scoring import service as scoring  # noqa: PLC0415

    row = await scoring.score_lead(db_session, lead, datetime.utcnow())
    labels = {r["label"] for r in row.reasons["activity"]}
    assert sum(1 for label in labels if label.startswith("Opened an email")) == 1  # the proxy open is logged but never scored
    assert any(label.startswith("Unsubscribed") for label in labels) and row.activity < 0 + 10  # the unsubscribe costs 50
    rotated = (await api.post(f"{EVENTS}/brevo/token", headers=h)).json()["token"]
    assert (await api.post(f"{EVENTS}/brevo", params={"token": made["token"]}, json=[])).status_code == 401 and rotated != made["token"]  # the old token stops working
    assert brevo.token_ok(rotated, rotated) and not brevo.token_ok(None, "x") and not brevo.token_ok("x", None)


async def test_replies_to_mass_and_abm_emails_go_to_the_person_named_for_them_and_earlier_ones_follow_when_a_name_is_saved(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    vinay_id, _vinay = await _person(db_session, "marketing", name="Vinay")
    avinash_id, avinash = await _person(db_session, "marketing", name="Avinash")
    unowned = await _keep(db_session, None, "Sure, does Thursday work?", kind="abm", sender="a@abmco.com")  # nobody is named yet
    assert unowned.owner_id is None
    saved = await api.put("/api/v2/lead-scoring/roles", json={"people": {"replies_mass": [str(vinay_id)], "replies_abm": [str(avinash_id)]}}, headers=h)
    assert saved.status_code == 200 and saved.json()["duties"]["replies_mass"]
    await db_session.refresh(unowned)
    assert unowned.owner_id == avinash_id  # the earlier ABM reply went to the person now named
    mass = await _keep(db_session, None, "What does pricing look like?", kind="mass", sender="m@massco.com")
    assert mass.owner_id == vinay_id
    mine = (await api.get(BASE, headers=avinash)).json()
    assert [r["from_email"] for r in mine["items"]] == ["a@abmco.com"] and mine["to_sort_mine"] == 1  # each sees their own
    sdr = await _keep(db_session, ceo, "Sure, does Thursday work?", kind="sdr", sender="s@sdrco.com")
    assert sdr.owner_id == ceo  # an SDR's own reply stays with that SDR
