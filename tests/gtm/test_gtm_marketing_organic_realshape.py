"""Every action a person presses on Organic and AEO, on rows shaped like the REAL ones (findings made by findings.apply from a site audit's answer; gaps made from hand B's normalised monitor answer, 'Engine: X. Cited instead: A, B.'): each one either does something the person can see or answers 409 in the exact words, never nothing. Nothing is sent or spent; Studio is a stand-in."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import func, select

from gtm.integrations.studio import AgentAccess
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_organic import refusals
from gtm.modules.marketing_plan import audits_in_ai_answers as monitor
from gtm.modules.marketing_plan import audits_run, findings
from gtm.modules.marketing_plan.audit_models import AuditRunRecord, FindingRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_content_addable_channels import _set_up
from tests.gtm.test_gtm_marketing_organic_reads import URL
from tests.gtm.test_gtm_marketing_organic_writes import _marketer, _world

SITE_ANSWER = {"findings": [
    {"title": "Meta description is missing", "detail": "The page has no meta description.", "channel": "Technical SEO and site fixes", "severity": "medium", "fingerprint": "seo-meta-1", "url": "https://www.beacon.li/blog/ai-agents-in-implementation"},
    {"title": "Title is longer than 60 characters", "detail": "The title is 74 characters.", "severity": "high", "url": "https://www.beacon.li/blog/implementation-checklist"}], "summary": "2 findings", "complete": False}
GAP_ANSWER = {"findings": [{"title": "How do I speed up enterprise SaaS implementations?", "detail": "Engine: ChatGPT. Cited instead: Whatfix, Pendo.", "prompt": "How do I speed up enterprise SaaS implementations?", "engine": "ChatGPT", "cited_instead": ["Whatfix", "Pendo"], "severity": "medium", "url": "https://www.beacon.li"}], "summary": "1 gap", "complete": False}


async def _apply(session, audit, user, answer, *, complete=False):
    run = AuditRunRecord(audit_id=audit.id, status="running", started_by_id=user, started_at=utc_now_naive())
    session.add(run)
    await session.flush()
    await findings.apply(session, audit, run, answer, complete=complete)
    run.status, run.ended_at = "succeeded", utc_now_naive()
    await session.flush()
    return (await session.scalars(select(FindingRecord).where(FindingRecord.audit_id == audit.id).order_by(FindingRecord.fingerprint))).all()


async def test_add_to_plan_on_a_real_finding_refuses_in_words_then_makes_one_visible_website_fix_and_says_so(api, db_session):
    me, mine = await _marketer(db_session, name="Vinay")
    _, seo, _, site = await _world(db_session)
    rows = await _apply(db_session, site, me, SITE_ANSWER)
    finding = next(r for r in rows if r.title.startswith("Meta"))
    refused = await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=mine)
    assert refused.status_code == 409 and refused.json()["detail"] == refusals.NOT_NEW_FLOW_FINDING
    assert await db_session.scalar(select(func.count()).select_from(Piece).where(Piece.finding_id == finding.id)) == 0
    seo.new_flow, seo.approver_user_id = True, await make_user(db_session, role="marketing_head")  # somebody approves Website fixes: the Technical SEO channel's approver
    await db_session.flush()
    made = await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=mine)
    body = made.json()
    assert made.status_code == 200 and body["already"] is False and body["message"] == "Website fix made: it is a draft piece in Pieces. Nothing was published or sent."
    piece = await db_session.get(Piece, uuid.UUID(body["piece_id"]))
    assert piece.kind == "site_fix" and piece.status == "draft" and piece.finding_id == finding.id and piece.link == "https://beacon.li/blog/ai-agents-in-implementation"  # the audits keep the page without its scheme; the piece links it as https
    assert body["piece_url"] == f"/marketing/pieces/{piece.id}"
    again = (await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=mine)).json()
    assert again["piece_id"] == body["piece_id"] and again["already"] is True and again["message"] == refusals.website_fix_already()
    row = next(f for f in (await api.get(f"{URL}/site-audit", headers=mine)).json()["findings"] if f["id"] == str(finding.id))
    assert row["piece_id"] == body["piece_id"] and row["piece_url"] == body["piece_url"]  # the row itself shows it: the page can swap the button for 'Open Website fix'
    assert await db_session.scalar(select(func.count()).select_from(Piece).where(Piece.finding_id == finding.id)) == 1


async def test_every_finding_action_does_something_visible_on_real_findings(api, db_session):
    me, mine = await _marketer(db_session, name="Vinay")
    _, seo, _, site = await _world(db_session)
    seo.owner_user_id = me
    rows = await _apply(db_session, site, me, SITE_ANSWER)
    meta = next(r for r in rows if r.title.startswith("Meta"))
    title = next(r for r in rows if r.title.startswith("Title"))
    assert meta.task_id is not None and title.task_id is not None  # the run itself made one task each
    fixed = (await api.post(f"{URL}/findings/{meta.id}/fix", headers=mine)).json()
    assert fixed["task_id"] == str(meta.task_id) and fixed["task_url"].endswith(str(meta.task_id))  # one task: pressing it again shows the same one
    assert await db_session.scalar(select(func.count()).select_from(tasks).where(tasks.c.source == "audit_finding")) == 2
    ignored = (await api.post(f"{URL}/findings/{title.id}/ignore", headers=mine)).json()
    assert ignored["status"] == "dismissed"
    listed = (await api.get(f"{URL}/site-audit", headers=mine)).json()
    assert [f["id"] for f in listed["findings"]] == [str(meta.id)] and listed["stats"]["open"] == 1  # the ignored row left the list
    later = await _apply(db_session, site, me, {"findings": [], "summary": "nothing", "complete": True}, complete=True)  # a later run no longer shows it
    shown = next(f for f in (await api.get(f"{URL}/site-audit", headers=mine)).json()["findings"] if f["id"] == str(meta.id))
    assert shown["status"] == "fixed" and shown["flag"] == "please_check" and shown["note"].startswith("Fixed on ")
    wrong = (await api.post(f"{URL}/findings/{meta.id}/still-wrong", headers=mine)).json()
    assert wrong["status"] == "open" and wrong["flag"] is None and wrong["note"].endswith("The task was reopened for Vinay.")
    assert (await db_session.scalar(select(tasks.c.status).where(tasks.c.id == meta.task_id))) == "open" and len(later) == 2
    await _apply(db_session, site, me, {"findings": [], "summary": "nothing", "complete": True}, complete=True)
    ok = (await api.post(f"{URL}/findings/{meta.id}/confirm-fixed", headers=mine)).json()
    assert ok["status"] == "fixed" and ok["flag"] is None


async def test_every_gap_action_does_something_visible_on_a_gap_made_from_hand_bs_answer(api, db_session):
    me, mine = await _marketer(db_session, name="Vinay")
    ai, _, ai_audit, _ = await _world(db_session)
    rows = await _apply(db_session, ai_audit, me, monitor.normalise_output(GAP_ANSWER))
    gap = rows[0]
    shown = (await api.get(f"{URL}/ai-answers", headers=mine)).json()["gaps"][0]
    assert (shown["prompt"], shown["engine"], shown["cited_instead"], shown["status"]) == ("How do I speed up enterprise SaaS implementations?", "ChatGPT", ["Whatfix", "Pendo"], "open")
    refused = await api.post(f"{URL}/gaps/{gap.id}/add-to-plan", headers=mine)
    assert refused.status_code == 409 and refused.json()["detail"] == refusals.NOT_NEW_FLOW_GAP
    await _set_up(db_session, "AI answers", me)
    await db_session.flush()
    slot = await api.post(f"{URL}/gaps/{gap.id}/add-to-plan", headers=mine)
    assert slot.status_code == 200 and slot.json()["slot_id"] and slot.json()["slot_date"]
    after = (await api.get(f"{URL}/ai-answers", headers=mine)).json()["gaps"][0]
    assert after["status"] == "in_plan" and after["slot_url"] == f"/marketing/content/plan?slot={slot.json()['slot_id']}"
    again = await api.post(f"{URL}/gaps/{gap.id}/add-to-plan", headers=mine)
    assert again.status_code == 409 and again.json()["detail"].startswith("Already in Plan: slot ")
    no = await api.post(f"{URL}/gaps/{gap.id}/ignore", headers=mine)  # an in-plan gap is not ignored (it has a slot): said in words
    assert no.status_code == 409 and no.json()["detail"].startswith("Not ignored: this gap is already in Plan (slot ")
    assert (await api.post(f"{URL}/gaps/{gap.id}/reopen", headers=mine)).json()["status"] == "in_plan"  # reopen changes nothing for a gap that is not ignored


class FakeStudio:
    def __init__(self):
        self.calls = []

    async def run_agent(self, access, *, agent_id, query, metadata):
        self.calls.append({"agent_id": agent_id, "query": json.loads(query)})


async def test_both_run_endpoints_start_one_run_when_everything_allows_it_and_say_why_when_not(api, db_session, monkeypatch):
    _, ceo = await _marketer(db_session, role="ceo")
    ai, seo, ai_audit, site = await _world(db_session)
    ai.setup = {"sections": {"AI-answers tracking": {"competitors": "Whatfix"}}}
    studio = FakeStudio()

    async def access(session):
        return AgentAccess(api_key="k", api_secret="s", user_id=None, callback_url="x", callback_token="t")

    async def plan(session, today=None):  # the monitor's one gate since hand B's rework: stood in, so no BeaconTrack read
        return monitor.Plan({"run_date": "2026-11-23", "beacon_domains": ["beacon.li"], "approved_facts": [], "tracked_vendors": []}, [{"question_id": "q1", "question": "q", "engine": "ChatGPT", "answer_text": "a", "cited_urls": [], "previous": None}]), None, []

    monkeypatch.setattr(audits_run, "studio_client", lambda: studio)
    monkeypatch.setattr(audits_run.connection, "agent_access", access)
    monkeypatch.setattr(monitor, "plan", plan)
    off = await api.post(f"{URL}/site-audit/run", headers=ceo)
    assert off.status_code == 409 and off.json()["detail"] == refusals.AUDITS_OFF and studio.calls == []
    await audits_run.set_enabled(db_session, True)
    ai_audit.enabled = site.enabled = True
    db_session.add(AssetRecord(asset_key="a-1", kind="article", title="A page", url="https://www.beacon.li/blog/a", status="posted", posted_at=utc_now_naive() - timedelta(days=3)))
    await db_session.flush()
    needs = await api.post(f"{URL}/site-audit/run", headers=ceo)  # an input the site audit needs is missing: said in the mock's words, no run, no Studio call
    assert needs.status_code == 409 and needs.json()["detail"] == "Needs input: the site default meta description was not provided. The preflight shows what was sent. No paid run was made."
    assert studio.calls == [] and await db_session.scalar(select(func.count()).select_from(AuditRunRecord).where(AuditRunRecord.audit_id == site.id, AuditRunRecord.status == "running")) == 0
    from gtm.modules.sourcing.settings import load

    row = await load(db_session)
    row.intent = {**(row.intent or {}), "site_default_meta": "Beacon automates enterprise SaaS implementation."}
    await db_session.flush()
    for path in ("ai-answers", "site-audit"):
        sent = await api.post(f"{URL}/{path}/run", headers=ceo)
        assert sent.status_code == 202 and sent.json()["run_id"], (path, sent.text)
    assert len(studio.calls) >= 2  # a Studio call per press (a stand-in: nothing was spent)


async def test_a_run_whose_summary_says_the_answer_was_cut_off_reads_as_partial_in_both_lists(api, db_session):
    me, mine = await _marketer(db_session)
    _, _, ai_audit, site = await _world(db_session)
    now = utc_now_naive()
    cut = "Partial: the answer was cut off (9 findings kept); re-run with fewer pages."
    db_session.add_all([AuditRunRecord(audit_id=site.id, status="succeeded", started_at=now, ended_at=now, summary=cut, found=9, new_found=5),
                        AuditRunRecord(audit_id=ai_audit.id, status="succeeded", started_at=now, ended_at=now, summary="Partial: the answer was cut off (2 findings kept); re-run with fewer prompts.", found=2)])
    await db_session.flush()
    site_run = (await api.get(f"{URL}/site-audit", headers=mine)).json()["runs"][0]
    ai_run = (await api.get(f"{URL}/ai-answers", headers=mine)).json()["runs"][0]
    assert (site_run["status"], site_run["message"]) == ("partial", cut)
    assert (ai_run["status"], ai_run["message"]) == ("partial", "Partial: the answer was cut off (2 findings kept); re-run with fewer prompts.")
