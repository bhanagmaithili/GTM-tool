"""Organic and AEO actions (hand D, slice 3): Add to Plan, Ignore, Reopen, Fix it, Confirm fixed, It is still wrong, Run now. Every refusal is checked as the person reads it (the API text, screen 6 words); nothing is sent, posted or spent, and no Studio call is made."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import func, select, text

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.marketing_organic import common, refusals, run_gate
from gtm.modules.marketing_plan import audits_run, seed
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_addable_channels import _set_up
from tests.gtm.test_gtm_marketing_organic_reads import MARKETING, URL

CHANNEL = "Technical SEO and site fixes"


async def _marketer(session, role="marketing", name=None):
    user = await make_user(session, role=role, **({"name": name} if name else {}))
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _world(session):
    await seed.apply(session, dry_run=False)
    await audits_run.load_known(session)
    ai = await session.scalar(select(ChannelRecord).where(ChannelRecord.name.like("AI answers%")))
    seo = await session.scalar(select(ChannelRecord).where(ChannelRecord.name.like("Technical SEO%")))
    return ai, seo, await session.scalar(select(AuditRecord).where(AuditRecord.key == "ai_answers")), await session.scalar(select(AuditRecord).where(AuditRecord.key == "site"))


def _gap(audit, **kw):
    now = utc_now_naive()
    return FindingRecord(audit_id=audit.id, fingerprint=str(uuid.uuid4())[:12], title="How do I speed up enterprise SaaS implementations?", detail="Engine: ChatGPT. Cited instead: Whatfix.", first_seen_at=now, last_seen_at=now, **kw)


def _finding(audit, **kw):
    now = utc_now_naive()
    return FindingRecord(audit_id=audit.id, fingerprint=str(uuid.uuid4())[:12], title="No meta description", detail="The page has no meta description", asset_ref="beacon.li/blog/ai-agents", severity="medium", first_seen_at=now, last_seen_at=now, **kw)


async def test_add_to_plan_for_a_gap_is_refused_in_the_exact_words_until_the_channel_is_on_the_new_flow_and_makes_one_slot_then_says_already_in_plan(api, db_session):
    me, mine = await _marketer(db_session)
    ai, _, audit, _ = await _world(db_session)
    gap = _gap(audit)
    db_session.add(gap)
    await db_session.flush()
    before = await db_session.scalar(select(func.count()).select_from(Run))
    refused = await api.post(f"{URL}/gaps/{gap.id}/add-to-plan", headers=mine)
    assert refused.status_code == 409 and refused.json()["detail"] == refusals.NOT_NEW_FLOW_GAP == "Not added: this channel is not on the new flow yet. Raghav approves the setup, then the CEO switches it on."
    assert await db_session.scalar(select(func.count()).select_from(Run)) == before  # nothing was made
    await _set_up(db_session, "AI answers", me)
    await db_session.flush()
    made = await api.post(f"{URL}/gaps/{gap.id}/add-to-plan", headers=mine)
    assert made.status_code == 200, made.text
    slot = made.json()
    run = await db_session.get(Run, uuid.UUID(slot["slot_id"]))
    assert run is not None and run.slot_state == "to_plan" and (run.brief or {}).get("topic") == gap.title  # the gap is the theme
    again = await api.post(f"{URL}/gaps/{gap.id}/add-to-plan", headers=mine)
    day = refusals.day(__import__("datetime").date.fromisoformat(slot["slot_date"]))
    assert again.status_code == 409 and again.json()["detail"] == f"Already in Plan: slot {day}."
    shown = (await api.get(f"{URL}/ai-answers", headers=mine)).json()["gaps"][0]
    assert (shown["status"], shown["slot_id"], shown["slot_url"]) == ("in_plan", slot["slot_id"], f"/marketing/content/plan?slot={slot['slot_id']}")


async def test_a_gap_is_ignored_by_a_named_person_and_reopened(api, db_session):
    _, mine = await _marketer(db_session, name="Vinay")
    _, _, audit, _ = await _world(db_session)
    gap = _gap(audit)
    db_session.add(gap)
    await db_session.flush()
    ignored = (await api.post(f"{URL}/gaps/{gap.id}/ignore", headers=mine)).json()
    assert ignored["status"] == "ignored" and ignored["ignored_by"] == "Vinay"
    reopened = (await api.post(f"{URL}/gaps/{gap.id}/reopen", headers=mine)).json()
    assert reopened["status"] == "open" and reopened["ignored_by"] is None
    assert (await api.post(f"{URL}/gaps/{uuid.uuid4()}/ignore", headers=mine)).status_code == 404


async def test_fix_it_makes_one_task_for_the_channel_owner_and_refuses_in_the_exact_words_when_there_is_nobody_to_give_it_to(api, db_session, monkeypatch):
    me, mine = await _marketer(db_session)
    _, seo, _, site = await _world(db_session)
    finding = _finding(site)
    db_session.add(finding)
    await db_session.flush()
    from gtm.modules.marketing_plan import findings as engine

    real = engine._task

    async def nobody(*a, **k):
        return None

    monkeypatch.setattr(engine, "_task", nobody)  # no one in Marketing can take it: hand C's ensure_task answers 409 and makes nothing
    refused = await api.post(f"{URL}/findings/{finding.id}/fix", headers=mine)
    assert refused.status_code == 409 and refused.json()["detail"] == refusals.NO_FIX_OWNER == "No task made: the channel has no fix owner. Set one under Audit in the channel setup."
    assert await db_session.scalar(select(FindingRecord.task_id).where(FindingRecord.id == finding.id)) is None
    monkeypatch.setattr(engine, "_task", real)
    other, _ = await _marketer(db_session)
    seo.owner_user_id = other
    await db_session.flush()
    first = (await api.post(f"{URL}/findings/{finding.id}/fix", headers=mine)).json()
    second = (await api.post(f"{URL}/findings/{finding.id}/fix", headers=mine)).json()
    assert first["task_id"] and first["task_id"] == second["task_id"] and first["task_url"].endswith(first["task_id"])  # one task per finding
    assert await db_session.scalar(select(func.count()).select_from(tasks).where(tasks.c.id == uuid.UUID(first["task_id"]))) == 1
    assert (await db_session.scalar(select(tasks.c.assigned_to_id).where(tasks.c.id == uuid.UUID(first["task_id"])))) == other  # the channel's owner gets it, not the person who pressed


async def test_add_to_plan_for_a_finding_follows_the_new_flow_and_asking_twice_returns_the_same_piece(api, db_session):
    me, mine = await _marketer(db_session)
    _, seo, _, site = await _world(db_session)
    finding = _finding(site)
    db_session.add(finding)
    await db_session.flush()
    refused = await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=mine)
    assert refused.status_code == 409 and refused.json()["detail"] == refusals.NOT_NEW_FLOW_FINDING == 'Not added: this channel is not on the new flow yet. Use "Fix it (make a task)" meanwhile.'
    assert await db_session.scalar(select(func.count()).select_from(Piece).where(Piece.finding_id == finding.id)) == 0
    seo.new_flow, seo.approver_user_id = True, await make_user(db_session, role="marketing_head")  # somebody approves Website fixes
    await db_session.flush()
    one = await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=mine)
    two = await api.post(f"{URL}/findings/{finding.id}/add-to-plan", headers=mine)
    assert one.status_code == 200 and two.status_code == 200 and one.json()["piece_id"] == two.json()["piece_id"] and (one.json()["already"], two.json()["already"]) == (False, True)
    piece = await db_session.get(Piece, uuid.UUID(one.json()["piece_id"]))
    assert piece.kind == "site_fix" and piece.status == "draft"  # a draft: nothing is published or sent


async def test_confirm_fixed_clears_the_flag_and_still_wrong_reopens_the_finding_and_its_task_with_the_mock_sentence(api, db_session):
    me, mine = await _marketer(db_session, name="Vinay")
    _, seo, _, site = await _world(db_session)
    seo.owner_user_id = me
    gone = _finding(site, status="fixed", flagged=True, closed_at=utc_now_naive())
    wrong = _finding(site, status="fixed", flagged=True, closed_at=utc_now_naive())
    db_session.add_all([gone, wrong])
    await db_session.flush()
    kept = (await api.post(f"{URL}/findings/{gone.id}/confirm-fixed", headers=mine)).json()
    assert kept["status"] == "fixed" and kept["flag"] is None
    assert (await api.post(f"{URL}/findings/{wrong.id}/still-wrong", headers=mine)).json()["status"] == "open"  # no task yet: only the finding reopens
    wrong.status, wrong.flagged = "open", False
    await api.post(f"{URL}/findings/{wrong.id}/fix", headers=mine)
    task = wrong.task_id or uuid.UUID((await api.post(f"{URL}/findings/{wrong.id}/fix", headers=mine)).json()["task_id"])
    closed = utc_now_naive() - timedelta(days=4)
    await db_session.execute(tasks.update().where(tasks.c.id == task).values(status="done", completed_at=closed))
    wrong.status, wrong.flagged = "fixed", True
    await db_session.flush()
    again = (await api.post(f"{URL}/findings/{wrong.id}/still-wrong", headers=mine)).json()
    assert again["status"] == "open" and again["flag"] is None
    assert again["note"] == refusals.still_there(common.ist_day(utc_now_naive()), common.ist_day(closed), "Vinay") and again["note"].endswith("The task was reopened for Vinay.")
    assert (await db_session.scalar(select(tasks.c.status).where(tasks.c.id == task))) == "open"  # the same task is open again, not a new one
    assert (await api.post(f"{URL}/findings/{gone.id}/ignore", headers=mine)).json()["status"] == "dismissed"


async def test_run_now_is_refused_in_the_exact_words_by_the_same_gate_a_preview_uses_and_never_calls_studio(api, db_session, monkeypatch):
    _, mine = await _marketer(db_session, role="ceo")
    await _world(db_session)
    calls = []
    monkeypatch.setattr(audits_run, "studio_client", lambda: type("S", (), {"run_agent": lambda *a, **k: calls.append(k)})())
    assert (await audits_run.enabled(db_session)) is False
    for path in ("site-audit", "ai-answers"):
        off = await api.post(f"{URL}/{path}/run", headers=mine)
        assert off.status_code == 409 and off.json()["detail"] == "Audit not run: audits are switched off. A marketing admin turns them on.", path
    assert (await run_gate.dry_run(db_session, "site")) == {"would_run": False, "refusal": refusals.AUDITS_OFF}

    async def said(session, kind):
        return f"SENTINEL {kind}"

    monkeypatch.setattr(run_gate, "refusal", said)  # one gate: the preview and the real run both read it
    assert (await run_gate.dry_run(db_session, "ai")) == {"would_run": False, "refusal": "SENTINEL ai"}
    refused = await api.post(f"{URL}/ai-answers/run", headers=mine)
    assert refused.status_code == 409 and refused.json()["detail"] == "SENTINEL ai" and calls == []


async def test_the_ai_answers_run_says_why_when_beacontrack_or_competitors_are_missing_and_a_marketer_who_is_not_an_admin_is_refused(api, db_session, monkeypatch):
    _, ceo = await _marketer(db_session, role="ceo")
    _, plain = await _marketer(db_session)
    _, _, ai_audit, _ = await _world(db_session)
    await audits_run.set_enabled(db_session, True)
    await db_session.flush()
    assert (await api.post(f"{URL}/ai-answers/run", headers=plain)).status_code == 403
    assert (await api.post(f"{URL}/site-audit/run", headers=plain)).status_code == 403
    assert (await api.post(f"{URL}/ai-answers/run", headers=ceo)).json()["detail"] == "Monitor not run: this audit is switched off. A marketing admin turns it on."  # the monitor's own-switch words (new wording, screen 6 has none)
    ai_audit.enabled = True
    await db_session.flush()
    assert (await api.post(f"{URL}/ai-answers/run", headers=ceo)).json()["detail"] == refusals.NO_BEACONTRACK
