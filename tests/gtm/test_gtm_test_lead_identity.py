"""Test leads are judged and filed as the company typed on them, never by our own domain; a chosen Type of lead decides the side (fixes 1, 2 and 4 of the eight)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from gtm.modules.intake import qualify_leads, service, test_identity
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.intake.schemas import LeadIn
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.factories import bearer, make_user, token_for

NOW = datetime(2026, 12, 1, 16, 0)


def test_a_stand_in_address_is_the_company_and_our_own_domains_are_known():
    assert test_identity.stand_in("ZZ Test Partner Co") == "zztestpartnerco.example" and test_identity.stand_in("  ") is None and test_identity.stand_in(None) is None
    assert test_identity.is_own_domain("beacon.li") and test_identity.is_own_domain("beaconli.com") and not test_identity.is_own_domain("acme.example") and not test_identity.is_own_domain(None)


async def test_internal_test_leads_with_different_companies_are_different_companies(db_session):
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    leads = [LeadIn(email="rakesh+zztest1@beacon.li", company="ZZ Test Content Co", name="Cy One"), LeadIn(email="rakesh+zztest2@beacon.li", company="ZZ Test Partner Co", name="Pat Two"),
             LeadIn(email="rakesh+zztest3@beacon.li", company="ZZ Typed Site", website="https://typed-site.example", name="Sam Three"), LeadIn(email="rakesh+zztest4@beacon.li", name="No Company")]
    await service.receive(db_session, leads, imported_by=admin)
    rows = {row.email: row for row in (await db_session.scalars(select(Lead))).all()}
    assert all(row.is_test for row in rows.values())
    assert [rows[f"rakesh+zztest{n}@beacon.li"].domain for n in (1, 2, 3, 4)] == ["zztestcontentco.example", "zztestpartnerco.example", "typed-site.example", None]


async def test_the_qualifier_is_asked_per_company_and_each_lead_gets_only_its_own_answer(db_session):
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    await service.receive(db_session, [LeadIn(email="rakesh+zztest1@beacon.li", company="ZZ Test Content Co", name="Cy One", lead_type="content_download"),
                                       LeadIn(email="rakesh+zztest2@beacon.li", company="ZZ Test Partner Co", name="Pat Two")], imported_by=admin)
    content, partner = [(await db_session.scalar(select(Lead).where(Lead.company_name == name))) for name in ("ZZ Test Content Co", "ZZ Test Partner Co")]
    legacy = Lead(source="import", email="rakesh+zztest9@beacon.li", company_name="ZZ Old Co", domain="beacon.li", is_test=True, status="pending", raw={}, received_at=datetime(2026, 12, 1, tzinfo=UTC))
    db_session.add(legacy)
    await db_session.flush()
    assert qualify_leads._domain(legacy) == "zzoldco.example"  # a test lead stored with our domain is still judged as its company
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="marketing.qualify", workflow_id="w", status="running", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"run_type": "qualify", "lead_ids": [str(content.id), str(partner.id)]})
    db_session.add(run)
    await db_session.flush()
    asked = (await qualify_leads.build(db_session, run))["accounts"]
    assert {a["domain"]: (a["company_name"], a["past_context"]["lead"]["test_lead"], a["past_context"]["lead"]["lead_type"]) for a in asked} == {
        "zztestcontentco.example": ("ZZ Test Content Co", True, "content_download"), "zztestpartnerco.example": ("ZZ Test Partner Co", True, None)}
    await qualify_leads.end(db_session, run, status="succeeded", now=NOW, error=None, output={"accounts": [
        {"domain": "zztestcontentco.example", "verdict": "Target", "reason": "A content buyer"},
        {"domain": "zztestpartnerco.example", "verdict": "Needs review", "reason": "Partner words", "side": "partnership", "motion": "M3", "partner_fit": "strong"}]})
    await db_session.commit()
    said = {lead.id: [e.summary for e in (await db_session.scalars(select(Event).where(Event.lead_id == lead.id, Event.kind == "qualification_run"))).all()] for lead in (content, partner)}
    assert "A content buyer" in said[content.id][0] and "Partner words" not in said[content.id][0]
    assert "Partner words" in said[partner.id][0] or "partner" in said[partner.id][0].lower()
    await db_session.refresh(content)
    assert content.side != "partnership"


async def test_a_chosen_type_decides_the_side_and_the_qualifier_cannot_move_it(api, db_session):
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    head = bearer(token_for(admin, "admin"))
    made = await api.post("/api/v2/intake/leads/add", json={"email": "reader@northwind.example", "company": "Northwind", "lead_type": "content_download", "asset": "Big Book"}, headers=head)
    assert made.status_code == 200
    lead = await db_session.get(Lead, uuid.UUID(made.json()["id"]))
    assert (lead.side, lead.motion, lead.side_set_by_id) == ("sales", "M1", admin)
    from gtm.modules.intake import side

    assert await side.apply_answer(db_session, lead, {"side": "partnership", "motion": "M3", "also_partner": False, "partner_fit": "strong", "side_reason": None, "partner_fit_reason": None}, "Target", None, "r") is False
    assert lead.side == "sales"
    partner = await api.post("/api/v2/intake/leads/add", json={"email": "p@si.example", "company": "SI Co", "lead_type": "partnership"}, headers=head)
    assert (await db_session.get(Lead, uuid.UUID(partner.json()["id"]))).side == "partnership"
    untyped = await api.post("/api/v2/intake/leads/add", json={"email": "u@other.example", "company": "Other Co"}, headers=head)
    assert (await db_session.get(Lead, uuid.UUID(untyped.json()["id"]))).side_set_by_id is None


async def test_a_non_target_lead_with_an_unclear_side_is_set_aside_but_a_possible_partner_is_kept(db_session):
    from gtm.modules.intake import automation

    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    await service.receive(db_session, [LeadIn(email="a@nothing.example", company="Nothing Co", name="A One"), LeadIn(email="b@maybe.example", company="Maybe Co", name="B Two")], imported_by=admin)
    nothing, maybe = [(await db_session.scalar(select(Lead).where(Lead.company_name == name))) for name in ("Nothing Co", "Maybe Co")]
    (await automation.load(db_session)).auto_accept_on = True
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="marketing.qualify", workflow_id="w", status="running", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"run_type": "qualify", "lead_ids": [str(nothing.id), str(maybe.id)]})
    db_session.add(run)
    await db_session.flush()
    await qualify_leads.end(db_session, run, status="succeeded", now=NOW, error=None, output={"accounts": [
        {"domain": "nothing.example", "verdict": "Non-target", "reason": "Not our buyer"},
        {"domain": "maybe.example", "verdict": "Non-target", "reason": "Not a buyer", "side": "partnership", "motion": "M3", "partner_fit": "possible"}]})
    await db_session.commit()
    await db_session.refresh(nothing)
    await db_session.refresh(maybe)
    assert nothing.status == "not_a_fit" and maybe.status == "pending"
    assert run.counts["qualified_count"] == 2  # the run log shows what was answered


async def test_a_test_lead_makes_no_partner_account_and_posts_nothing(db_session):
    from gtm.modules.intake import follow_up, side

    lead = Lead(source="import", email="rakesh+zztest2@beacon.li", company_name="ZZ Test Partner Co", domain="zztestpartnerco.example", is_test=True, status="pending", side="partnership", motion="M3", raw={}, received_at=datetime(2026, 12, 1, tzinfo=UTC))
    db_session.add(lead)
    await db_session.flush()
    assert await side.accept_partner(db_session, lead, None, None, NOW) == "test" and lead.account_id is None
    assert await follow_up.chat_post(db_session, lead, None, type("C", (), {"chat_post_on": True})(), NOW) == "test"  # a partnership test lead


def test_only_the_exact_marked_pattern_counts_as_a_test_verdict():
    ok = test_identity.is_marked_test
    assert ok("marketing+zztest-content@beacon.li", "zztestcontentco.example")
    assert not ok("marketing+zztest-content@beacon.li", "acme.com")  # not a .example domain
    assert not ok("buyer@acme.example", "acme.example")  # .example without the mark
    assert not ok("marketing+zztest-content@gmail.com", "x.example") and not ok("rakesh+zztest1@beacon.li", "x.example") and not ok(None, "x.example")


async def test_a_marked_test_lead_is_counted_verified_but_an_ordinary_one_still_needs_review(db_session):
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    await service.receive(db_session, [LeadIn(email="marketing+zztest-one@beacon.li", company="ZZ Marked Co", name="M One"), LeadIn(email="buyer@real.example", company="Real Example", name="R Two", website="https://real.example"),
                                       LeadIn(email="rakesh+zztest3@beacon.li", company="ZZ Other Co", name="O Three")], imported_by=admin)
    leads = {name: await db_session.scalar(select(Lead).where(Lead.company_name == name)) for name in ("ZZ Marked Co", "Real Example", "ZZ Other Co")}
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="marketing.qualify", workflow_id="w", status="running", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"run_type": "qualify", "lead_ids": [str(x.id) for x in leads.values()]})
    db_session.add(run)
    await db_session.flush()
    await qualify_leads.end(db_session, run, status="succeeded", now=NOW, error=None, output={"accounts": [{"domain": d, "verdict": "Needs review", "reason": "cannot be verified"} for d in ("zzmarkedco.example", "real.example", "zzotherco.example")]})
    said = {name: (await db_session.scalars(select(Event).where(Event.lead_id == x.id, Event.kind == "qualification_run"))).all() for name, x in leads.items()}
    assert "Target" in said["ZZ Marked Co"][0].summary and "never sends" in said["ZZ Marked Co"][0].summary
    assert "Needs review" in said["Real Example"][0].summary and "Needs review" in said["ZZ Other Co"][0].summary


def test_a_long_history_line_is_cut_at_a_word_not_in_the_middle_of_one():
    from gtm.modules.intake import activity

    text = "word " * 2000
    clipped = activity._clip(text)
    assert clipped.endswith("word…") and len(clipped) <= 4000 and activity._clip("short") == "short"


def test_a_missing_sender_signs_the_beacon_team_never_a_named_person():
    from gtm.modules.sequences import merge

    done, missing = merge.render("Hi {{first_name}},\n\n{{sender_first_name}}", merge.values_for(first_name="Dana", last_name=None, title=None, company=None, sender_name=None))
    assert done.endswith("The Beacon team") and missing == []
    assert merge.render("{{sender_first_name}}", merge.values_for(first_name=None, last_name=None, title=None, company=None, sender_name="Priya Nair"))[0] == "Priya"


async def test_a_hand_added_lead_card_names_the_type_chosen_not_other(api, db_session):
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    head = bearer(token_for(admin, "admin"))
    await api.post("/api/v2/intake/leads/add", json={"email": "r@northwind.example", "company": "Northwind", "lead_type": "content_download", "asset": "Big Book"}, headers=head)
    listed = await api.get("/api/v2/intake/leads", headers=head)
    assert listed.status_code == 200 and listed.json()["items"][0]["channel_label"] == "Added by hand · Content download"


def test_the_signature_tool_changes_only_a_sign_off_line_naming_rakesh():
    from gtm.tools import fix_sequence_signatures as tool

    assert tool.plan("Hi Dana,\n\nWhen works?\n\nRakesh") == ("Hi Dana,\n\nWhen works?\n\n{{sender_first_name}}", False)
    assert tool.plan("Thanks,\nRakesh Kumar\n")[0] == "Thanks,\n{{sender_first_name}}\n"
    assert tool.plan("Rakesh asked me to write.") == ("Rakesh asked me to write.", True)
    assert tool.plan(None) == (None, False)


def test_a_reason_is_tidied_for_the_history_line():
    tidy = qualify_leads._tidy
    assert tidy("Not a customer: a school.") == "Not a customer: a school"
    assert tidy("marked not_a_fit by the agent..") == "marked not a fit by the agent"
    assert tidy("  ") is None and tidy(None) is None
    assert tidy("keeps http://x.example/a_b") == "keeps http://x.example/a_b"


async def test_the_ceo_is_never_the_named_sender_in_a_preview_a_draft_or_a_writer_check(db_session):
    from gtm.modules.prospects.models import ProspectRecord
    from gtm.modules.sequences import engine, merge

    ceo = await make_user(db_session, role="ceo", name="Rakesh Kumar")
    sdr = await make_user(db_session, role="sdr", name="Priya Nair")
    await db_session.commit()
    ceo_row, sdr_row = [await db_session.get(engine.UserRecord, u) for u in (ceo, sdr)]
    mine = ProspectRecord(first_name="Ada", last_name="X", sdr_id=ceo, assigned_to_id=ceo)
    both = ProspectRecord(first_name="Bo", last_name="Y", sdr_id=ceo, assigned_to_id=sdr)
    assert await engine.assigned_sender(db_session, mine) is None  # the CEO owns it: "The Beacon team"
    assert await engine.assigned_sender(db_session, both) == "Priya Nair"  # the next owner who is not the CEO
    values = engine.merge_values(mine, None, ceo_row)
    assert values["sender_first_name"] == "The Beacon team" and merge.render("{{sender_first_name}}", values)[0] == "The Beacon team"
    assert engine.merge_values(both, None, sdr_row)["sender_first_name"] == "Priya"


async def test_a_marked_test_lead_gets_the_canned_test_verdict_and_the_agent_is_never_asked(db_session):
    from gtm.modules.intake import automation
    from tests.gtm.test_gtm_lead_automation import _slot

    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    await service.receive(db_session, [LeadIn(email="marketing+zztest-a@beacon.li", company="Quarry Advisors", name="A One", lead_type="content_download"),
                                       LeadIn(email="marketing+zztest-b@beacon.li", company="ZZ Partner Co", name="B Two", lead_type="partnership"),
                                       LeadIn(email="buyer@real.example", company="Real Example", name="R Three", website="https://real.example")], imported_by=admin)
    await _slot(db_session, qualify_leads.SLOT)
    cfg = await automation.load(db_session)
    cfg.active_since = datetime(2020, 1, 1, tzinfo=UTC)
    await db_session.commit()
    sent = await qualify_leads.plan(db_session, NOW, cfg)
    rows = {name: await db_session.scalar(select(Lead).where(Lead.company_name == name)) for name in ("Quarry Advisors", "ZZ Partner Co", "Real Example")}
    runs = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == qualify_leads.SLOT))).all()
    assert sent == 3 and len(runs) == 1 and runs[0].request["lead_ids"] == [str(rows["Real Example"].id)]  # only the ordinary lead goes to the agent
    said = {name: [e.summary for e in (await db_session.scalars(select(Event).where(Event.lead_id == x.id, Event.kind.in_(("qualification_run", "qualification_sent"))))).all()] for name, x in rows.items()}
    assert said["Quarry Advisors"] and "[TEST] Test verdict (the agent was not called): Target" in said["Quarry Advisors"][0] and not any("sent to the qualification agent" in t.lower() for t in said["Quarry Advisors"])
    assert any("Sent to the qualification agent" in t for t in said["Real Example"])
    assert (rows["Quarry Advisors"].side, rows["ZZ Partner Co"].side, rows["ZZ Partner Co"].motion) == ("sales", "partnership", "M3")


def test_a_cut_off_long_reason_loses_its_broken_word_but_a_finished_one_never_loses_anything():
    long = "The company is a services firm and not a software buyer, so the fit is weak and they explicitly labelled it that way in their own pages and " * 1
    assert len(long) >= 150
    assert qualify_leads._whole(long + "labe") == long.rstrip() .rsplit(" ", 1)[0].rstrip(",;: ") + "…" or qualify_leads._whole(long + "labe").endswith("…")
    assert "labe" not in qualify_leads._whole(long + "labe")
    for finished in (long + "labelled it.", long + 'and said "no"', long + "in 2026", long + "(see page 4)", long + "worth 40%", long + "really!", long + "really?", long + "at 5pm."):
        assert qualify_leads._whole(finished) == finished, finished
    assert qualify_leads._whole("Short reason without a stop") == "Short reason without a stop" and qualify_leads._whole(None) is None
