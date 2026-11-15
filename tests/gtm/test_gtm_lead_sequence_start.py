"""M1 lead flow: an assigned marketing lead's person becomes a prospect and joins the sequence for its lead type. Ships OFF; nothing sends; the assignment always stands."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from gtm.modules.intake import activity, automation, sequence_start
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.intake.models import LeadSequenceRuleRecord
from gtm.modules.intake.schemas import AutomationChange
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.platform.auth import Actor
from gtm.platform.identity import UserRecord
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

NOW = datetime(2026, 11, 14, 15, 0)
STEP = {"kind": "email", "wait_amount": 0, "wait_unit": "business_days", "email_mode": "auto", "subject": "Hi {{first_name}}", "body": "Hello {{first_name}}."}
ALL_DAY = {"window_start": "00:00", "window_end": "23:59", "days": [0, 1, 2, 3, 4, 5, 6]}


def test_lead_type_from_channel_and_form():
    assert sequence_start.lead_type("website", "Request a demo") == "demo_request"
    assert sequence_start.lead_type("other:webinar", None) == "event" and sequence_start.lead_type(None, "Summit booth scan") == "event"
    assert sequence_start.lead_type("paid:linkedin", "Ebook download") == "ad_content"
    assert sequence_start.lead_type(None, None) is None and sequence_start.lead_type("other:hand", "hand") is None


async def _world(api, db_session, *, with_account=True, reviewed=True):
    admin = await make_user(db_session, role="admin", name="Annie Admin")
    sdr = await make_user(db_session, role="sdr", name="Mahesh")
    headers = bearer(token_for(admin, "admin"))
    seq = (await api.post("/api/v2/sequences", json={"name": "Demo inbound"}, headers=headers)).json()["id"]
    await api.put(f"/api/v2/sequences/{seq}/draft", json={"steps": [STEP]}, headers=headers)
    await api.patch(f"/api/v2/sequences/{seq}", json={"settings": ALL_DAY}, headers=headers)
    assert (await api.post(f"/api/v2/sequences/{seq}/publish", json={}, headers=headers)).status_code == 200
    row = await db_session.get(SequenceRecord, uuid.UUID(seq))
    row.reviewed = reviewed
    account = await make_account(db_session, name="Northwind", domain="northwind.example") if with_account else None
    lead = Lead(source="api", email="cy@northwind.example", first_name="Cy", last_name="Foe", company_name="Northwind", domain="northwind.example", title="VP Sales", channel="website", form="Request a demo",
                message="We want to see it", status="marketing_lead", raw={"linkedin_url": "https://www.linkedin.com/in/cyfoe"}, received_at=datetime(2026, 12, 1, tzinfo=UTC))
    db_session.add(lead)
    await db_session.flush()
    cfg = await automation.load(db_session)
    await automation.save(db_session, Actor(user_id=admin, email="a@beacon.li", name="Annie Admin", role="admin"), AutomationChange(sequence_on=True))
    db_session.add(LeadSequenceRuleRecord(id=uuid.uuid4(), position=0, name="Demo", lead_type="demo_request", sequence_id=uuid.UUID(seq)))
    await db_session.commit()
    return lead, await db_session.get(UserRecord, sdr), cfg, account, uuid.UUID(seq)


async def _kinds(db_session, lead):
    return [(e.kind, e.summary) for e in (await db_session.scalars(select(Event).where(Event.lead_id == lead.id).order_by(Event.at, Event.id))).all()]


async def test_switch_ships_off_and_the_map_is_validated(api, db_session):
    cfg = await automation.load(db_session)
    assert cfg.sequence_on is False and cfg.unassigned_notice_on is False
    admin = await make_user(db_session, role="admin")
    token = bearer(token_for(admin, "admin"))
    ok = await api.put("/api/v2/intake/automation", json={"sequence_on": True, "unassigned_notice_on": True}, headers=token)
    assert ok.status_code == 200 and ok.json()["sequence_on"] and ok.json()["unassigned_notice_on"]
    assert (await api.get("/api/v2/intake/automation/sequence-rules", headers=token)).json() == {"rules": []}
    missing = await api.put("/api/v2/intake/automation/sequence-rules", json={"rules": [{"sequence_id": str(uuid.uuid4())}]}, headers=token)
    assert missing.status_code == 422
    bad_type = await api.put("/api/v2/intake/automation/sequence-rules", json={"rules": [{"lead_type": "webinar", "sequence_id": str(uuid.uuid4())}]}, headers=token)
    assert bad_type.status_code == 422


async def test_rules_are_saved_in_order_for_admins_only_and_must_be_review_and_send(api, db_session):
    lead, sdr, cfg, account, seq = await _world(api, db_session)
    admin = await make_user(db_session, role="admin")
    head, other = bearer(token_for(admin, "admin")), bearer(token_for(sdr.id, "sdr"))
    body = {"rules": [{"name": "Events", "lead_type": "event", "sequence_id": str(seq)}, {"name": "Anything", "sequence_id": str(seq), "channel_prefix": "web"}]}
    assert (await api.put("/api/v2/intake/automation/sequence-rules", json=body, headers=other)).status_code == 403
    saved = (await api.put("/api/v2/intake/automation/sequence-rules", json=body, headers=head)).json()["rules"]
    assert [r["name"] for r in saved] == ["Events", "Anything"]
    row = await db_session.get(SequenceRecord, seq)
    row.reviewed = False
    await db_session.commit()
    assert (await api.put("/api/v2/intake/automation/sequence-rules", json=body, headers=head)).status_code == 422


def test_the_first_active_matching_rule_wins_and_blank_fields_match_anything():
    mk = lambda position, **f: LeadSequenceRuleRecord(id=uuid.uuid4(), position=position, active=f.pop("active", True), sequence_id=uuid.uuid4(), created_at=None, **f)  # noqa: E731
    facts = {"workspace_name": "sales", "motion": "M1", "kind": "event", "key_id": None, "channel": "Events:Summit", "form": "Booth scan"}
    first, second, catch_all = mk(0, lead_type="demo_request"), mk(1, active=False, lead_type="event"), mk(2, channel_prefix="events", form_contains="booth")
    assert sequence_start.pick_rule([catch_all, second, first], **facts) is catch_all
    assert sequence_start.pick_rule([first, second], **facts) is None
    assert sequence_start.pick_rule([mk(0, motion="M3")], **facts) is None and sequence_start.pick_rule([mk(0, workspace="sales", motion="m1")], **facts) is not None


async def test_a_draft_sequence_is_not_enrolled_and_day_one_drafts_are_asked_for_when_the_drafter_is_on(api, db_session, monkeypatch):
    from gtm.modules.sequences import enroll as enroll_module

    async def room(*args, **kwargs):
        return 5

    monkeypatch.setattr(enroll_module.capacity, "room_today", room)
    from gtm.modules.outreach.models import OutreachDraftRecord
    from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord

    lead, sdr, cfg, account, seq = await _world(api, db_session)
    row = await db_session.get(SequenceRecord, seq)
    row.status = "draft"
    await db_session.flush()
    assert await sequence_start.start(db_session, lead, sdr, cfg, NOW) == "held"
    assert any("sequence not live" in s for _, s in await _kinds(db_session, lead))
    row.status = "active"
    slot = await db_session.get(StudioJobSlotRecord, "outreach_drafter")
    slot.enabled, slot.kind, slot.studio_id = True, "agent", "agent-x"
    await db_session.commit()
    lead.prospect_id = None
    result = await sequence_start.start(db_session, lead, sdr, cfg, NOW)
    kinds = await _kinds(db_session, lead)
    assert result == "enrolled", kinds
    assert any("asked for from the drafter now" in s for _, s in kinds)
    assert (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "outreach_drafter"))).first() is not None
    assert (await db_session.scalars(select(OutreachDraftRecord).where(OutreachDraftRecord.drafting_run_id.is_not(None)))).first() is not None


async def test_an_assigned_lead_gets_a_prospect_and_a_review_enrolment(api, db_session):
    lead, sdr, cfg, account, seq = await _world(api, db_session)
    result = await sequence_start.start(db_session, lead, sdr, cfg, NOW)
    assert result in ("enrolled", "queued"), await _kinds(db_session, lead)  # queued when the SDR has no room today
    prospect = await db_session.get(ProspectRecord, lead.prospect_id)
    assert (prospect.company_id, prospect.sdr_id, prospect.lead_origin, prospect.linkedin_url) == (account, sdr.id, "marketing", "https://www.linkedin.com/in/cyfoe")
    assert "We want to see it" in prospect.personalization_notes
    enrol = (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == prospect.id))).one()
    assert enrol.sender_id == sdr.id and enrol.sequence_id == seq
    kinds = [k for k, _ in await _kinds(db_session, lead)]
    assert "prospect_added" in kinds and "sequence_started" in kinds


async def test_the_same_person_is_matched_not_duplicated(api, db_session):
    lead, sdr, cfg, account, _ = await _world(api, db_session)
    existing = await make_prospect(db_session, account, email="cy@northwind.example", first_name="Cyrus", title="Old title")
    await sequence_start.start(db_session, lead, sdr, cfg, NOW)
    assert lead.prospect_id == existing
    assert (await db_session.scalar(select(ProspectRecord.title).where(ProspectRecord.id == existing))) == "Old title"
    assert len((await db_session.scalars(select(ProspectRecord).where(ProspectRecord.email == "cy@northwind.example"))).all()) == 1


async def test_no_account_no_prospect_and_a_history_line(api, db_session):
    lead, sdr, cfg, _, _ = await _world(api, db_session, with_account=False)
    assert await sequence_start.start(db_session, lead, sdr, cfg, NOW) == "skipped"
    assert lead.prospect_id is None and any(k == "sequence_held" and "not an account yet" in s for k, s in await _kinds(db_session, lead))


async def test_unknown_type_partner_and_unreviewed_sequences_are_held_with_the_reason(api, db_session):
    lead, sdr, cfg, _, _ = await _world(api, db_session, reviewed=False)
    assert await sequence_start.start(db_session, lead, sdr, cfg, NOW) == "held"
    assert any("not a Review and send" in s for _, s in await _kinds(db_session, lead))
    lead.channel, lead.form = None, "hand"
    assert await sequence_start.start(db_session, lead, sdr, cfg, NOW) == "skipped"
    lead.channel, lead.form, lead.raw = "website", "Request a demo", {"motion": "M3"}
    assert await sequence_start.start(db_session, lead, sdr, cfg, NOW) == "skipped"
    texts = [s for _, s in await _kinds(db_session, lead)]
    assert any("can't be told" in s for s in texts) and any("Partner lead: not enrolled until decided." in s for s in texts)


async def test_a_held_person_is_never_forced_and_a_failure_never_raises(api, db_session, monkeypatch):
    lead, sdr, cfg, account, _ = await _world(api, db_session)
    await make_prospect(db_session, account, email="cy@northwind.example", do_not_contact=True)
    assert await sequence_start.start(db_session, lead, sdr, cfg, NOW) == "held"
    assert not (await db_session.scalars(select(EnrollmentRecord))).all()

    async def boom(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(sequence_start, "_account_of", boom)
    assert await sequence_start.start(db_session, lead, sdr, cfg, NOW) == "held"
    assert any("failed at account" in s for _, s in await _kinds(db_session, lead))


async def test_the_drafter_context_has_an_inbound_lead_block_only_for_a_lead_person(api, db_session):
    from gtm.modules.context import service as context

    lead, sdr, cfg, account, _ = await _world(api, db_session)
    await sequence_start.start(db_session, lead, sdr, cfg, NOW)
    built = await context.for_contact(db_session, lead.prospect_id, NOW)
    assert built["inbound_lead"]["form"] == "Request a demo" and built["inbound_lead"]["message"] == "We want to see it"
    other = await make_prospect(db_session, account, email="x@northwind.example")
    assert "inbound_lead" not in await context.for_contact(db_session, other, NOW)


async def test_the_inbound_block_carries_event_topic_and_asked_content_but_no_contact_details(api, db_session):
    from sqlalchemy import update

    from gtm.modules.context import service as context
    from gtm.modules.intake.models import InboundLeadRecord

    lead, sdr, cfg, account, _ = await _world(api, db_session)
    await sequence_start.start(db_session, lead, sdr, cfg, NOW)
    prospect_id, lead_id = lead.prospect_id, lead.id
    await db_session.execute(update(InboundLeadRecord).where(InboundLeadRecord.id == lead_id).values(
        channel="events:SaaStr 2026", form="Booth scan", raw={"phone": "+1 555 0100", "linkedin_url": "https://linkedin.com/in/x", "topic": "onboarding automation", "content_asked": "the ROI guide", "secret": "x"}))
    await db_session.flush()
    db_session.expire_all()
    block = (await context.for_contact(db_session, prospect_id, NOW))["inbound_lead"]
    assert block["event"] == "SaaStr 2026" and block["lead_type"] == "event"
    assert block["details"] == {"topic": "onboarding automation", "content_asked": "the ROI guide"}


async def test_the_inbound_prompt_is_used_only_for_a_lead_person_and_only_once_saved(api, db_session):
    from gtm.modules.outreach import drafter
    from gtm.modules.prompts.models import PromptRecord
    from gtm.modules.prompts.vocabulary import EMAIL_INBOUND, EMAIL_NEW, EMAIL_REPLY, LINKEDIN_INBOUND, LINKEDIN_MESSAGE

    lead, sdr, cfg, account, _ = await _world(api, db_session)
    await sequence_start.start(db_session, lead, sdr, cfg, NOW)
    person = lead.prospect_id
    other = await make_prospect(db_session, account, email="y@northwind.example")
    assert await drafter.resolve_key(db_session, EMAIL_NEW, person) == EMAIL_NEW  # nobody has saved it: off
    db_session.add(PromptRecord(key=EMAIL_INBOUND, instructions="Reply to their interest."))
    await db_session.flush()
    assert await drafter.resolve_key(db_session, EMAIL_NEW, person) == EMAIL_INBOUND
    assert await drafter.resolve_key(db_session, EMAIL_NEW, other) == EMAIL_NEW  # not a lead person
    assert await drafter.resolve_key(db_session, EMAIL_REPLY, person) == EMAIL_REPLY  # replies keep their own prompt
    assert await drafter.resolve_key(db_session, LINKEDIN_MESSAGE, person) == LINKEDIN_MESSAGE  # that one is still off
    db_session.add(PromptRecord(key=LINKEDIN_INBOUND, instructions="x"))
    await db_session.flush()
    assert await drafter.resolve_key(db_session, LINKEDIN_MESSAGE, person) == LINKEDIN_INBOUND


async def test_settle_with_the_switch_off_adds_no_prospect(api, db_session):
    lead, sdr, cfg, account, _ = await _world(api, db_session)
    cfg.sequence_on = False
    await db_session.flush()
    await automation._follow_up(db_session, lead, sdr, cfg, NOW)
    assert lead.prospect_id is None
    assert activity.KINDS.count("sequence_started") == 1


async def test_tick_with_the_notice_switch_off_writes_no_notification(api, db_session):
    from sqlalchemy import text

    from gtm.modules.intake import automation as auto

    assert (await auto.load(db_session)).unassigned_notice_on is False
    assert await auto.tick(db_session, NOW) == 0
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE type = 'unassigned_marketing' OR dedup_key LIKE 'unassigned_marketing:%'")) == 0
