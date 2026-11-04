"""What the prospect page reads from the agents: buying role, the grade rule, do not contact, their research and intent, and asking for more contacts."""
from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import select

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events.models import EventParticipationRecord, EventRecord
from gtm.modules.intent.models import IntentAlertRecord, IntentSignalRecord, IntentWatchRecord
from gtm.modules.research import call
from gtm.modules.research.sources import Registry
from gtm.modules.sequences.rules import can_be_emailed
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_prospect_runs import set_slot


async def _ids(api, token, query):
    body = (await api.get(f"/api/v2/prospects?tz=UTC&{query}", headers=bearer(token))).json()
    return {item["id"] for item in body["items"]}


async def test_the_page_and_the_sender_agree_on_who_can_be_emailed(api, db_session):
    token = token_for(await make_user(db_session, role="admin"), "admin")
    account = await make_account(db_session)
    people = {
        "existing": await make_prospect(db_session, account),
        "graded_a": await make_prospect(db_session, account, email_grade="A", email_status="valid"),
        "found_ungraded": await make_prospect(db_session, account, email_grade="C"),
        "bounced": await make_prospect(db_session, account, email_status="bounced"),
        "elsewhere": await make_prospect(db_session, account, email_grade="A", email_status="elsewhere"),
        "opted_out": await make_prospect(db_session, account, do_not_contact=True, do_not_contact_reason="Opted out in the campaign history"),
        "no_address": await make_prospect(db_session, account, email=None),
        "personal": await make_prospect(db_session, account, email="pat@gmail.com", email_grade="A", email_status="valid"),
    }
    wanted = {"personal": False, "existing": True, "graded_a": True, "found_ungraded": False, "bounced": False, "elsewhere": False, "opted_out": False, "no_address": False}
    rows = (await api.get(f"/api/v2/prospects?tz=UTC&account_id={account}&limit=50", headers=bearer(token))).json()["items"]
    shown = {row["id"]: row["email_sendable"] for row in rows}
    assert {name: shown[str(pid)] for name, pid in people.items()} == wanted

    for name, pid in people.items():
        row = next(item for item in rows if item["id"] == str(pid))
        record = SimpleNamespace(email=row["email"], email_grade=row["email_grade"], email_status=row["email_status"], do_not_contact=row["do_not_contact"])
        assert can_be_emailed(record) is wanted[name]

    sendable = await _ids(api, token, f"account_id={account}&email=sendable&limit=50")
    held = await _ids(api, token, f"account_id={account}&email=do_not_send&limit=50")
    assert sendable == {str(people["existing"]), str(people["graded_a"])}
    assert held == {str(people[name]) for name in ("found_ungraded", "bounced", "elsewhere", "opted_out", "personal")}


async def test_buying_role_and_prospecting_state_filter_the_list(api, db_session):
    token = token_for(await make_user(db_session, role="admin"), "admin")
    account = await make_account(db_session)
    champion = await make_prospect(db_session, account, title="Director of Implementation", buying_role="champion", prospect_status="ready")
    waiting = await make_prospect(db_session, account, buying_role="adjacent", prospect_status="pending_review")
    blank = await make_prospect(db_session, account, do_not_contact=True)

    assert await _ids(api, token, f"account_id={account}&role=champion") == {str(champion)}
    assert await _ids(api, token, f"account_id={account}&role=none") == {str(blank)}
    assert await _ids(api, token, f"account_id={account}&prospect_status=pending_review") == {str(waiting)}
    assert await _ids(api, token, f"account_id={account}&prospect_status=do_not_contact") == {str(blank)}
    assert await _ids(api, token, f"account_id={account}&prospect_status=none") == {str(blank)}


async def test_the_record_carries_what_prospecting_and_the_migration_found(api, db_session):
    token = token_for(await make_user(db_session, role="admin"), "admin")
    account = await make_account(db_session)
    person = await make_prospect(
        db_session, account, buying_role="economic_buyer", persona_match="core", prospect_status="ready", why_this_person="Runs delivery", evidence_url="https://example.com/ps", rank=2,
        phone_type="mobile", phone_status="invalid", history_outcome="replied_positive", touch_count=9, last_channel="call", cooldown_until=date(2026, 12, 1), source_detail="Sheet: Pat",
        past_companies=[{"name": "Globex", "domain": "globex.example"}],
        enrichment_data={"prospecting": {"location": "Austin, TX", "left_company_suspected": True, "email_other_company": "pat@globex.example"}, "prospecting_conflicts": {"title": {"ours": "VP", "studio": "SVP"}}, "migration_conflicts": [{"field": "phone", "value": "+1555", "from": "Pat/sheet.xlsx"}, {"field": "email", "value": "x@y.z", "from_contact": "abc"}]},
    )  # fmt: skip

    body = (await api.get(f"/api/v2/prospects/{person}", headers=bearer(token))).json()

    assert body["buying_role"] == "economic_buyer" and body["why_this_person"] == "Runs delivery" and body["rank"] == 2
    assert body["location"] == "Austin, TX" and body["left_company_suspected"] is True and body["email_other_company"] == "pat@globex.example"
    assert body["phone_status"] == "invalid" and body["history_outcome"] == "replied_positive" and body["cooldown_until"] == "2026-12-01" and body["past_companies"] == ["Globex"]
    assert {(c["field"], c["value"], c["source"]) for c in body["conflicts"]} == {("title", "SVP", "Studio"), ("phone", "+1555", "Pat/sheet.xlsx"), ("email", "x@y.z", "A merged record")}


async def test_intel_reads_the_agents_not_the_old_score(api, db_session):
    token = token_for(await make_user(db_session, role="admin"), "admin")
    account = await make_account(db_session, name="Acme", domain="acme.com")
    person = await make_prospect(db_session, account)
    other = await make_prospect(db_session, account, first_name="Sam")
    now = utc_now_naive()
    empty = await api.get(f"/api/v2/prospects/{person}/intel", headers=bearer(token))
    assert empty.status_code == 200 and empty.json() == {"research": None, "intent": None, "signals": [], "events": [], "deals": []}

    # A row moved over from the old Backlog has no research, and its fit is the old score.
    db_session.add(SourcingAccountRecord(section="sales", motion="M1", domain="acme.com", company_name="Acme", company_id=account, status="backlog", research={}, research_history=[], routing_notes=[], icp_fit=9, created_at=now, updated_at=now))
    await db_session.flush()
    assert (await api.get(f"/api/v2/prospects/{person}/intel", headers=bearer(token))).json()["research"] is None

    row = (await db_session.scalars(select(SourcingAccountRecord).where(SourcingAccountRecord.company_id == account))).one()
    row.research, row.verdict, row.tier, row.icp_fit, row.intent = {"reason": "Fits M1", "icp_why": "Complex rollouts", "intent_why": "Hiring PS", "key_signals": ["Hiring consultants"]}, "Target", "A", 8, 7
    db_session.add(IntentWatchRecord(domain="acme.com", company_name="Acme", company_id=account, segment="hot", last_score=7, last_checked_at=now))
    db_session.add(IntentAlertRecord(idempotency_key="k1", domain="acme.com", title="New VP of Services", status="open", silent=True, triggers=[], payload={}))
    db_session.add(IntentSignalRecord(domain="acme.com", company_id=account, source="intent_agent", polarity="positive", type="hiring", detail="Hiring 3 PS leads", is_trigger=False, created_at=now))
    db_session.add(IntentSignalRecord(contact_id=person, company_id=account, source="salesnav", polarity="positive", type="job_change", detail="Moved into the VP role", is_trigger=True, created_at=now - timedelta(days=5)))
    db_session.add(IntentSignalRecord(contact_id=other, company_id=account, source="salesnav", polarity="positive", type="post", detail="Dismissed one", is_trigger=False, triage="dismissed", created_at=now))
    await make_deal(db_session, account, name="Acme deal", stage="demo_done")
    await make_deal(db_session, account, name="Old deal", stage="closed_lost")
    event = EventRecord(name="TSIA Interact", beacon_attending=True, date_start=date(2026, 11, 20), pre_alerts_sent=[])
    db_session.add(event)
    await db_session.flush()
    db_session.add(EventParticipationRecord(event_id=event.id, company_id=account, edition_year=2026, role="sponsor", confirmed=True, rejected=False))
    db_session.add(EventParticipationRecord(event_id=event.id, company_id=account, edition_year=2025, role="exhibitor", confirmed=True, rejected=True))
    await db_session.flush()

    body = (await api.get(f"/api/v2/prospects/{person}/intel", headers=bearer(token))).json()

    assert body["research"]["icp_why"] == "Complex rollouts" and body["research"]["icp_fit"] == 8 and body["research"]["signals"] == ["Hiring consultants"]
    assert body["intent"]["score"] == 7 and body["intent"]["segment"] == "hot" and body["intent"]["alert"] == "New VP of Services"
    assert [signal["detail"] for signal in body["signals"]] == ["Moved into the VP role", "Hiring 3 PS leads"] and body["signals"][0]["about_them"] is True
    assert [deal["name"] for deal in body["deals"]] == ["Acme deal"] and body["deals"][0]["on_deal"] is False
    assert [(event["name"], event["role"], event["edition_year"], event["date"]) for event in body["events"]] == [("TSIA Interact", "sponsor", 2026, "2026-11-20")]


async def test_asking_for_more_contacts_starts_one_run_and_spends_nothing_twice(api, db_session):
    rep = await make_user(db_session, role="sdr")
    token = token_for(rep, "sdr")
    await set_slot(db_session)
    account = await make_account(db_session, name="Acme", domain="acme.com", sdr_id=rep)  # spec 51.3: the account's own AE or SDR

    first = await api.post(f"/api/v2/prospects/accounts/{account}/more-contacts", headers=bearer(token))
    assert first.status_code == 202 and first.json()["queued"] is True
    second = await api.post(f"/api/v2/prospects/accounts/{account}/more-contacts", headers=bearer(token))
    assert second.status_code == 409 and "used your retry" in second.json()["detail"]  # one retry per account per rep
    runs = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["company_id"].astext == str(account)))).all()
    assert len(runs) == 1 and runs[0].request["mode"] == "new" and runs[0].started_by_id == rep

    company = await db_session.get(AccountRecord, account)
    company.prospected_at = utc_now_naive() - timedelta(hours=2)
    await db_session.flush()
    assert (await api.post(f"/api/v2/prospects/accounts/{account}/more-contacts", headers=bearer(token))).status_code == 409


async def test_more_contacts_refuses_what_it_cant_or_shouldnt_look_at(api, db_session):
    token = token_for(await make_user(db_session, role="admin"), "admin")
    await set_slot(db_session)
    unresolved = await make_account(db_session, name="No domain", domain="no-domain.unknown")
    assert (await api.post(f"/api/v2/prospects/accounts/{unresolved}/more-contacts", headers=bearer(token))).status_code == 422
    parked = await make_account(db_session, name="Parked", domain="parked.com", account_status="not_a_fit")
    assert (await api.post(f"/api/v2/prospects/accounts/{parked}/more-contacts", headers=bearer(token))).status_code == 409
    other = await make_user(db_session, role="marketing")
    fine = await make_account(db_session, name="Fine", domain="fine.com")
    assert (await api.post(f"/api/v2/prospects/accounts/{fine}/more-contacts", headers=bearer(token_for(other, "marketing")))).status_code == 403
    await set_slot(db_session, enabled=False)
    assert (await api.post(f"/api/v2/prospects/accounts/{fine}/more-contacts", headers=bearer(token))).status_code == 409


async def test_the_call_brief_leads_with_who_they_are_and_what_happened(api, db_session):
    rep = await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Brief Co", domain="brief.example")
    person = await make_prospect(db_session, account, email="pat@brief.example", buying_role="champion", why_this_person="Owns onboarding", evidence_url="https://example.com/pat", linkedin_status="sent")
    now = utc_now_naive()
    await add_activity(db_session, contact_id=person, type="email", email_subject="Timelines", content="Hi", created_at=now - timedelta(days=3))
    await add_activity(db_session, contact_id=person, type="email", content="Not now, try in Q1", metadata={"event": "reply_received", "reply_category": "not_now"}, created_at=now - timedelta(days=1))
    await add_activity(db_session, contact_id=person, type="call", ai_summary="Spoke for two minutes", created_at=now - timedelta(hours=2))
    db_session.add(IntentSignalRecord(domain="brief.example", company_id=account, source="intent_agent", polarity="positive", type="hiring", detail="Hiring PS leads", is_trigger=False, created_at=now))
    await insert_row(db_session, "signals", company_id=account, signal_type="funding", source="news", title="Series C", created_at=now)
    await db_session.flush()

    brief = (await api.get(f"/api/v2/calls/brief/{person}", headers=bearer(token_for(rep, "sdr")))).json()

    assert brief["buying_role"] == "champion" and brief["why_this_person"] == "Owns onboarding" and brief["evidence_url"] == "https://example.com/pat"
    assert [signal["title"] for signal in brief["signals"]] == ["Hiring PS leads", "Series C"]
    assert brief["last_reply"]["category"] == "not_now" and "Not now" in brief["last_reply"]["summary"]
    assert brief["last_call_summary"] == "Spoke for two minutes"
    assert brief["campaign"]["emails_sent"] == 1 and brief["campaign"]["last_subject"] == "Timelines" and brief["campaign"]["linkedin_status"] == "sent"
    # A reply isn't an email they got from us.
    assert brief["last_email"]["subject"] == "Timelines"


def test_call_prep_reads_the_role_and_marks_old_notes_as_old():
    prospect = SimpleNamespace(
        name="Pat Lee", title="Director of Implementation", seniority="director", buying_role="champion", why_this_person="Owns onboarding", evidence_url="https://example.com/pat", linkedin_url=None, timezone=None,
        do_not_contact=True, do_not_contact_reason="Opted out", history_outcome="no_reply", cooldown_until=None, conversation_starter="Congrats on 2024", personalization_notes=None, enrichment_data={}, persona="technical_evaluator",
    )  # fmt: skip
    text = call._person(prospect, None)
    assert "Buying role: champion" in text and "Why prospecting picked them: Owns onboarding" in text and "Do not contact: Opted out" in text
    assert "Older conversation starter, possibly out of date: Congrats on 2024" in text and "technical_evaluator" not in text


def test_call_prep_gets_the_agents_context_with_keys_to_cite():
    registry = Registry()
    context = {
        "account": {"company_id": "c1", "name": "Acme", "research_summary": {"icp_why": "Complex rollouts"}},
        "contact": {"contact_id": "p1"},
        "signals": [{"type": "hiring", "source": "intent_agent", "detail": "Hiring PS leads", "date": "2026-10-20", "seen_at": "2026-10-21", "source_url": "https://example.com/jobs"}],
        "events": [{"name": "TSIA", "edition_year": 2026, "role": "sponsor", "source_url": None}],
        "stage_notes": [{"note": "Budget in Q1"}],
        "pauses": [{"reason": "replied_not_now"}],
    }
    text = call.agents_context(context, registry)
    for wanted in ("icp why: Complex rollouts", "hiring: Hiring PS leads", "[crm:signal:0]", "TSIA 2026 sponsor", "Budget in Q1", "replied_not_now"):
        assert wanted in text
    assert registry.cite(["crm:signal:0"]) == [1]
    assert call.agents_context(None, Registry()) == ""
