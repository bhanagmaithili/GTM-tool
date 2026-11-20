"""FAQ follow-up: the model is a setting (Haiku 5.5 or Sonnet 5.5, a FAKE client only), per-model cost is readable, Partnerships FAQ suggestions have their own reviewers, and 'both' suggestions stay off Marketing's page."""
from __future__ import annotations

import dataclasses
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, update

from gtm.modules.faq import audience, notify, service, suggest
from gtm.modules.faq import meetings_source as source
from gtm.modules.faq import model_extract as me
from gtm.modules.faq import model_settings as ms
from gtm.modules.faq import model_usage as mu
from gtm.modules.faq.models import FaqRecord, FaqSuggestionRecord
from gtm.platform import ai, workspace
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.identity import BY_KEY, CAPABILITY_DEFAULTS, UserPermissionRecord, capabilities_for
from tests.gtm.test_gtm_faq_bell import bells
from tests.gtm.test_gtm_faq_meetings import two_calls
from tests.gtm.test_gtm_faq_model import FakeModel, turn_on
from tests.gtm.test_gtm_outreach import admin_actor, now, rep_actor

HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-5"


class Recording(FakeModel):
    """The fake client, also remembering which model id each request named."""

    def __init__(self, reply=None):
        super().__init__(reply)
        self.models: list[str] = []

    async def create(self, **kwargs):
        self.models.append(kwargs["model"])
        return await super().create(**kwargs)


async def change(session, actor, **fields):
    return await ms.put_faq_model_settings(ms.FaqModelSettingsChange(**fields), session, actor)


# ---- (1) the model is a setting ----
async def test_the_default_is_haiku_and_put_accepts_haiku_and_sonnet_by_id_or_name(db_session):
    admin = await admin_actor(db_session)
    first = await ms.get_faq_model_settings(db_session, admin)
    assert (first.model_name, first.model_label, first.on) == (HAIKU, "Haiku 5.5", False) and first.allowed_models == {HAIKU: "Haiku 5.5", SONNET: "Sonnet 5.5"}
    assert (await change(db_session, admin, model_name="Sonnet 5.5")).model_name == SONNET
    assert (await change(db_session, admin, model_name=HAIKU)).model_label == "Haiku 5.5"
    assert (await change(db_session, admin, model_name=SONNET)).model_name == SONNET
    assert (await change(db_session, admin, daily_cap_usd=0.25)).model_name == SONNET, "another change leaves the model alone"


@pytest.mark.parametrize("bad", ["claude-opus-5-5", "gpt-4", "", "haiku 4.5", "Sonnet"])
async def test_any_other_model_is_refused_with_a_422_and_nothing_changes(db_session, bad):
    admin = await admin_actor(db_session)
    await change(db_session, admin, model_name=SONNET)
    with pytest.raises(Unprocessable) as refused:
        await change(db_session, admin, model_name=bad, on=True)
    assert refused.value.status == 422 and "Haiku 5.5" in str(refused.value.detail if hasattr(refused.value, "detail") else refused.value)
    after = await ms.get_faq_model_settings(db_session, admin)
    assert after.model_name == SONNET and after.on is False


async def test_a_rep_cannot_read_or_change_the_model(db_session):
    rep = await rep_actor(db_session)
    with pytest.raises(Forbidden):
        await change(db_session, rep, model_name=SONNET)
    with pytest.raises(Forbidden):
        await ms.get_faq_model_settings(db_session, rep)


async def test_an_unset_or_invalid_stored_value_falls_back_to_the_default(db_session):
    assert await me.model_name(db_session) == HAIKU
    row = await me.load_settings(db_session)
    row.event_sweeps = {**(row.event_sweeps or {}), mu.MODEL_KEY: {"value": "claude-opus-5-5"}}
    await db_session.flush()
    assert await me.model_name(db_session) == HAIKU


async def test_the_extractor_reads_the_selected_model_at_run_time_and_the_note_names_it(db_session, monkeypatch):
    fake = Recording()
    rep, admin = await rep_actor(db_session), await admin_actor(db_session)
    await two_calls(db_session, rep.user_id)
    await turn_on(db_session, monkeypatch, fake)
    await change(db_session, admin, model_name="Sonnet 5.5")
    assert await suggest.run(db_session, now()) == 3
    assert fake.models == [SONNET, SONNET]
    note = (await suggest.last_extras(db_session))["meetings"]["note"]
    assert note.startswith("model: Sonnet 5.5, 2 calls, ~$0.0600 today")  # 10k in x $2 + 1k out x $10 per million = $0.03 a call
    assert {m for (m,) in (await db_session.execute(select(ai.AiCall.model))).all()} == {SONNET}


async def test_changing_the_model_reads_a_remembered_call_afresh_so_the_two_can_be_compared(db_session, monkeypatch):
    fake = Recording()
    rep, admin = await rep_actor(db_session), await admin_actor(db_session)
    await two_calls(db_session, rep.user_id)
    await turn_on(db_session, monkeypatch, fake)
    await suggest.run(db_session, now())
    await source.read(db_session, now())
    assert fake.models == [HAIKU, HAIKU], "same model: remembered, not asked again"
    await change(db_session, admin, model_name=SONNET)
    await source.read(db_session, now())
    assert fake.models == [HAIKU, HAIKU, SONNET, SONNET]


async def test_the_daily_cap_applies_to_whichever_model_is_selected(db_session, monkeypatch):
    fake = Recording()
    rep, admin = await rep_actor(db_session), await admin_actor(db_session)
    await two_calls(db_session, rep.user_id)
    await turn_on(db_session, monkeypatch, fake, cap=0.03)
    await change(db_session, admin, model_name=SONNET)
    reading = await source.read(db_session, now())
    assert fake.models == [SONNET], "one Sonnet call ($0.03) reaches the cap, the second call is not made"
    assert "cap reached" in (reading.note or "") and reading.note.startswith("model: Sonnet 5.5, 1 calls")
    assert len(reading.found) == 6, "the rules read the other call"


def _usage(inp, out):
    return SimpleNamespace(input_tokens=inp, output_tokens=out, cache_read_input_tokens=0, cache_creation_input_tokens=0)


async def test_per_model_totals_for_today_and_the_last_days_come_from_the_call_log(db_session):
    admin = await admin_actor(db_session)
    for model, inp, out, outcome in [(HAIKU, 10_000, 1_000, "ok"), (HAIKU, 20_000, 2_000, "ok"), (SONNET, 10_000, 1_000, "ok"), (SONNET, 0, 0, "timeout"), (HAIKU, 10_000, 1_000, "ok")]:
        ai.log_call(db_session, user_id=None, feature=me.FEATURE, model=model, usage=_usage(inp, out) if outcome == "ok" else None, latency_ms=1, outcome=outcome)
    db_session.add(ai.AiCall(feature="research.agent", model=HAIKU, input_tokens=5, output_tokens=5, cost_usd=Decimal(9), outcome="ok"))  # another feature: never counted here
    await db_session.flush()
    first = await db_session.scalar(select(ai.AiCall.id).where(ai.AiCall.model == HAIKU, ai.AiCall.feature == me.FEATURE).order_by(ai.AiCall.id).limit(1))
    await db_session.execute(update(ai.AiCall).where(ai.AiCall.id == first).values(created_at=func.now() - func.make_interval(0, 0, 0, 3)))  # a Haiku call three days ago
    view = await ms.get_faq_model_settings(db_session, admin)
    today, recent = {u.model: u for u in view.today}, {u.model: u for u in view.recent}
    assert (today[HAIKU].calls, today[HAIKU].input_tokens, today[HAIKU].output_tokens) == (2, 30_000, 3_000)
    assert today[HAIKU].cost_usd == pytest.approx(0.0045) and today[HAIKU].avg_cost_usd == pytest.approx(0.00225)
    assert (today[SONNET].calls, today[SONNET].failed) == (1, 1) and today[SONNET].cost_usd == pytest.approx(0.03) and today[SONNET].avg_cost_usd == pytest.approx(0.03)
    assert (recent[HAIKU].calls, recent[HAIKU].input_tokens, recent[SONNET].calls) == (3, 40_000, 1) and recent[HAIKU].cost_usd == pytest.approx(0.006)
    assert view.recent_days == 7 and view.spent_today_usd == pytest.approx(0.0345)


# ---- (2) the Partnerships reviewer capability ----
def test_the_capability_exists_and_no_role_holds_it_by_default():
    assert BY_KEY[audience.PARTNER].group == "Partnerships" and all(flags[audience.PARTNER] is False for flags in CAPABILITY_DEFAULTS.values())


async def person(session, role="ae", *caps):
    actor = await rep_actor(session, role)
    for cap in caps:
        session.add(UserPermissionRecord(user_id=actor.user_id, capability=cap, allowed=True))
    await session.flush()
    return dataclasses.replace(actor, capabilities=await capabilities_for(session, role, actor.user_id))


async def suggestion(session, via, question, workspace_="both", status="pending"):
    row = FaqSuggestionRecord(id=uuid.uuid4(), question=question, rep_answer="It does.", answers=["It does."], review_for=[], question_key=question[:40], asked_count=2, status=status, workspace=workspace_, created_at=now(), added_via=via)
    session.add(row)
    await session.flush()
    return row


async def team(session):
    admin = await admin_actor(session)
    return admin, await person(session, "ae", audience.PARTNER), await person(session, "ae", audience.SALES), await person(session, "ae", audience.PARTNER, audience.SALES), await person(session, "ae")


def test_classification_uses_added_via():
    assert audience.audience("meeting_partner") == audience.audience("email_partner") == audience.audience("single_call_partner") == {"partner"}
    assert audience.audience("meeting_mixed") == {"sales", "partner"}
    assert audience.audience(None) == audience.audience("meeting") == audience.audience("zippy", "sales") == {"sales"}
    assert audience.audience("zippy", "partner") == {"partner"}


async def test_each_suggestion_rings_its_own_reviewers_and_a_person_in_both_sets_gets_one_bell(db_session):
    admin, partner, sales, both, nobody = await team(db_session)
    await suggestion(db_session, "meeting_partner", "Does Beacon work with partner portals?")
    await suggestion(db_session, "meeting", "Does Beacon send data to a sales tool?")
    await suggestion(db_session, "meeting_mixed", "Does Beacon keep an audit trail of changes?")
    assert await notify.tell(db_session, now()) == 4
    titles = {name: [r.title for r in await bells(db_session, who.user_id)] for name, who in (("admin", admin), ("partner", partner), ("sales", sales), ("both", both), ("nobody", nobody))}
    assert titles == {"admin": ["3 new FAQ suggestions to review"], "partner": ["2 new FAQ suggestions to review"], "sales": ["2 new FAQ suggestions to review"], "both": ["3 new FAQ suggestions to review"], "nobody": []}
    assert sorted(await notify.reviewers(db_session, "partner")) == sorted([admin.user_id, partner.user_id, both.user_id])
    assert sorted(await notify.reviewers(db_session, "sales")) == sorted([admin.user_id, sales.user_id, both.user_id])


async def test_a_partnerships_only_batch_does_not_ring_sales_only_reviewers(db_session):
    admin, partner, sales, both, _ = await team(db_session)
    await suggestion(db_session, "email_partner", "Can partners white-label the reply drafts?")
    await notify.tell(db_session, now())
    assert [await bells(db_session, who.user_id) != [] for who in (admin, partner, sales, both)] == [True, True, False, True]


async def test_the_suggestions_tab_lists_only_what_the_person_may_review(db_session):
    admin, partner, sales, both, nobody = await team(db_session)
    for via, q in (("meeting_partner", "How do partners get their own approvals?"), ("meeting", "How does the sales team approve drafts?"), ("meeting_mixed", "How are approvals logged for audit?")):
        await suggestion(db_session, via, q)
    seen = {name: sorted(s.question[:8] for s in (await service.page(db_session, who)).suggestions) for name, who in (("admin", admin), ("partner", partner), ("sales", sales), ("both", both), ("nobody", nobody))}
    assert seen == {"admin": ["How are ", "How do p", "How does"], "partner": ["How are ", "How do p"], "sales": ["How are ", "How does"], "both": ["How are ", "How do p", "How does"], "nobody": []}
    assert (await service.page(db_session, partner)).can_edit and not (await service.page(db_session, nobody)).can_edit


async def test_review_actions_follow_the_same_split_and_a_stranger_gets_403(db_session):
    admin, partner, sales, both, nobody = await team(db_session)
    theirs = await suggestion(db_session, "meeting_partner", "Can a partner lead approve partner replies?")
    ours = await suggestion(db_session, "meeting", "Can an AE approve a sales reply?")
    body = service.FaqIn(question="Can a partner lead approve replies?", answer="Yes, a partner lead can approve them.", workspace="partner")
    for who in (nobody, sales):
        with pytest.raises(Forbidden):
            await service.accept(db_session, who, theirs.id, body, now())
    with pytest.raises(Forbidden):
        await service.dismiss(db_session, nobody, theirs.id, now())
    for call in (service.accept(db_session, partner, ours.id, body, now()), service.dismiss(db_session, partner, ours.id, now())):
        with pytest.raises(Forbidden):
            await call
    with pytest.raises(Forbidden):
        await service.accept(db_session, partner, theirs.id, service.FaqIn(question=body.question, answer=body.answer, workspace="sales"), now())
    page = await service.accept(db_session, partner, theirs.id, body, now())
    assert page.suggestions == [] and (await db_session.scalar(select(FaqRecord.workspace).where(FaqRecord.question == body.question))) == "partner"  # (the Sales page lists Sales and both FAQs only)
    assert (await db_session.get(FaqSuggestionRecord, theirs.id)) is None
    await service.dismiss(db_session, admin, ours.id, now())  # an admin keeps every review right
    assert (await service.accept(db_session, both, (await suggestion(db_session, "meeting_mixed", "Do both sets of reviewers see this one?")).id, service.FaqIn(question="Do both sets see this?", answer="Yes, both do.", workspace="both"), now())).suggestions == []


async def test_a_partnerships_reviewer_edits_only_partnerships_faqs_directly(db_session):
    partner = await person(db_session, "ae", audience.PARTNER)
    await service.add(db_session, partner, service.FaqIn(question="How do partners join?", answer="They ask their lead.", workspace="partner"), now())
    mine = await db_session.scalar(select(FaqRecord.id).where(FaqRecord.question == "How do partners join?"))
    with pytest.raises(Forbidden):
        await service.add(db_session, partner, service.FaqIn(question="How do reps join?", answer="They ask their head.", workspace="sales"), now())
    sales_faq = FaqRecord(id=uuid.uuid4(), question="Sales only?", answer="Yes.", status="approved", workspace="sales", created_at=now(), updated_at=now(), use_count=0)
    db_session.add(sales_faq)
    await db_session.flush()
    with pytest.raises(Forbidden):
        await service.archive(db_session, partner, sales_faq.id, now())
    await service.archive(db_session, partner, mine, now())


async def test_the_real_capability_is_not_granted_to_anyone_by_code(db_session):
    _, _, _, _, nobody = await team(db_session)
    assert audience.PARTNER not in nobody.capabilities and all(audience.PARTNER not in flags for flags in [{k for k, v in f.items() if v} for f in CAPABILITY_DEFAULTS.values()])


# ---- (3) 'both' suggestions off Marketing's page ----
async def test_marketing_lists_only_its_own_pending_suggestions_but_still_the_approved_faqs_marked_both(db_session):
    admin = await admin_actor(db_session)
    await suggestion(db_session, "meeting", "A suggestion found in Sales calls?", "both")
    await suggestion(db_session, "meeting", "A suggestion Zippy added in Marketing?", "marketing")
    await suggestion(db_session, "meeting", "A suggestion Zippy added in Sales?", "sales")
    db_session.add(FaqRecord(id=uuid.uuid4(), question="An approved shared FAQ?", answer="Yes.", status="approved", workspace="both", created_at=now(), updated_at=now(), use_count=0))
    await db_session.flush()
    try:
        workspace.scope(db_session, workspace.MARKETING)
        page = await service.page(db_session, admin)
        assert [s.question for s in page.suggestions] == ["A suggestion Zippy added in Marketing?"] and [f.question for f in page.faqs] == ["An approved shared FAQ?"]
        workspace.scope(db_session, workspace.SALES)
        assert len((await service.page(db_session, admin)).suggestions) == 2
    finally:
        workspace.scope(db_session, workspace.SALES)


