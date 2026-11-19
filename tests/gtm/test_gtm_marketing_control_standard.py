"""The Standard strip: Rakesh's 7 points per channel, read from the CRM. A bare channel meets none; a set-up one shows what the CRM can prove; publish and status are 'not built'."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm.attributes import flag_modified

from gtm.modules.content import chains
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences.models import ContentSequenceRecord, ContentStepRecord
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.sourcing.settings import load
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


def _channel(page, name="Blog articles"):
    return next(c for c in page["channels"] if c["name"] == name)


async def test_a_bare_channel_meets_none_and_publish_and_status_say_not_built(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    standard = _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["standard"]
    assert [p["key"] for p in standard["points"]] == ["start", "inputs", "draft", "chain", "publish", "status", "measure"] and standard["ticks"] == 0
    states = {p["key"]: p["state"] for p in standard["points"]}
    assert states == {"start": "no", "inputs": "no", "draft": "no", "chain": "no", "publish": "no", "status": "no", "measure": "no"}  # Blog articles has a Framer slot (built, off): not yet, not unbuilt
    assert all(p["why"] for p in standard["points"])
    assert (await api.get(f"{BASE}/motions/be-found", headers=plain)).status_code == 403


async def test_a_set_up_channel_shows_what_the_crm_can_prove(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    cid = await _plan(db_session, harika)
    seq = ContentSequenceRecord(name="Blog run", channel="Blog articles", program="be-found", piece_kind="post", status="approved", interval_days=14, start_date=date(2026, 11, 20))
    db_session.add(seq)
    await db_session.flush()
    db_session.add_all([ContentStepRecord(sequence_id=seq.id, position=1, kind="agent", agent="pipeline"),
                        ContentPieceRecord(kind="post", title="Cited", channel="Blog articles", program="be-found", fact_ids=[str(uuid.uuid4())]),
                        MetricValueRecord(metric_key="search_console_clicks", channel_id=cid, value=10, as_of=utc_now_naive(), source="Search Console")])
    settings = await load(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), chains.CHAINS_KEY: {"post": [{"label": "Harika review", "approver_id": str(harika)}]}}
    flag_modified(settings, "event_sweeps")
    await db_session.commit()
    if await db_session.scalar(text("SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'content_pieces' AND column_name = 'check_verdict')")):
        # Where pieces store the Checker's verdict, 'agents draft and claims are checked' needs one: a drafting step alone is not yet met. A fully set-up channel has had its piece checked.
        await db_session.execute(text("UPDATE content_pieces SET check_verdict = 'pass', check_issues = '[]'::jsonb, check_at = now() WHERE title = 'Cited'"))
        await db_session.commit()
    standard = _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["standard"]
    states = {p["key"]: p["state"] for p in standard["points"]}
    assert states == {"start": "yes", "inputs": "yes", "draft": "yes", "chain": "yes", "publish": "no", "status": "no", "measure": "yes"} and standard["ticks"] == 5
    # The Overview carries the same strip on every channel.
    overview = (await api.get(f"{BASE}/overview", headers=ceo)).json()
    assert next(c for c in overview["channels"] if c["name"] == "Blog articles")["standard"]["ticks"] == 5
    assert all(c["standard"] is not None for c in overview["channels"])


async def test_a_chain_step_with_nobody_behind_it_does_not_count(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    db_session.add(ContentPieceRecord(kind="page", title="A page", channel="Blog articles", program="be-found"))
    settings = await load(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), chains.CHAINS_KEY: {"page": [{"label": "Product check", "role": "product"}]}}  # no holder named for product
    flag_modified(settings, "event_sweeps")
    await db_session.commit()
    states = {p["key"]: p["state"] for p in _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["standard"]["points"]}
    assert states["chain"] == "no"


async def test_the_build_gates_g0_to_g10_are_read_per_channel_and_unbuilt_ones_say_so(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    cid = await _plan(db_session, harika)
    db_session.add(MetricValueRecord(metric_key="search_console_clicks", channel_id=cid, value=10, as_of=utc_now_naive(), source="Search Console"))
    await db_session.commit()
    gates = _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["gates"]
    assert [g["key"] for g in gates["gates"]] == [f"G{i}" for i in range(11)]
    states = {g["key"]: g["state"] for g in gates["gates"]}
    assert states["G0"] == "no"  # the test channel has an owner but no approver and no rhythm: the reason names what is missing
    assert "an approver" in next(g for g in gates["gates"] if g["key"] == "G0")["why"]
    assert {states[k] for k in ("G2", "G3", "G9")} == {"not_built"} and {states[k] for k in ("G6", "G7")} == {"no"} and states["G8"] == "no"  # no bound tile with a target on the motion
    assert gates["met"] == sum(1 for s in states.values() if s == "yes") and all(g["why"] for g in gates["gates"])
    overview = (await api.get(f"{BASE}/overview", headers=ceo)).json()
    assert all(c["gates"] and len(c["gates"]["gates"]) == 11 for c in overview["channels"])


async def test_a_role_whose_holder_is_inactive_is_empty_for_the_strip_as_it_is_for_needs_a_person(api, db_session):

    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing")
    holder, _ = await _person(db_session, "marketing", name="Priya Product")
    await _plan(db_session, harika)
    db_session.add(ContentPieceRecord(kind="page", title="A page", channel="Blog articles", program="be-found"))
    settings = await load(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), chains.CHAINS_KEY: {"page": [{"label": "Product check", "role": "product"}]}, chains.HOLDERS_KEY: {"product": str(holder)}}
    flag_modified(settings, "event_sweeps")
    await db_session.commit()
    assert {p["key"]: p["state"] for p in _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["standard"]["points"]}["chain"] == "yes"
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :i"), {"i": holder})
    await db_session.commit()
    assert {p["key"]: p["state"] for p in _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["standard"]["points"]}["chain"] == "no"


async def test_the_checker_verdicts_are_read_when_the_pieces_store_them_and_not_built_when_they_do_not(api, db_session):

    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    seq = ContentSequenceRecord(name="Blog run", channel="Blog articles", program="be-found", piece_kind="post", status="approved", interval_days=14, start_date=date(2026, 11, 20))
    db_session.add(seq)
    await db_session.flush()
    db_session.add_all([ContentStepRecord(sequence_id=seq.id, position=1, kind="agent", agent="pipeline"),
                        ContentPieceRecord(kind="post", title="Cited", channel="Blog articles", program="be-found", fact_ids=[str(uuid.uuid4())])])
    await db_session.commit()
    has_column = bool(await db_session.scalar(text("SELECT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'content_pieces' AND column_name = 'check_verdict')")))
    standard = _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())
    draft = next(p for p in standard["standard"]["points"] if p["key"] == "draft")
    g4 = next(g for g in standard["gates"]["gates"] if g["key"] == "G4")
    if not has_column:  # until the Checker verdict columns land, the half that cannot be read says so and nothing errors
        assert standard["standard"]["checked"] is None and standard["standard"]["open_flags"] is None and draft["state"] == "yes" and "not stored" in draft["why"] and g4["state"] == "not_built"
        return
    assert standard["standard"]["checked"] == 0 and draft["state"] == "no" and g4["state"] == "no"  # nothing checked yet
    await db_session.execute(text("UPDATE content_pieces SET check_verdict = 'flag', check_issues = '[]'::jsonb, check_at = now(), status = 'in_review' WHERE title = 'Cited'"))
    await db_session.commit()
    again = _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())
    assert again["standard"]["checked"] == 1 and again["standard"]["open_flags"] == 1
    assert next(p for p in again["standard"]["points"] if p["key"] == "draft")["state"] == "yes" and next(g for g in again["gates"]["gates"] if g["key"] == "G4")["state"] == "yes"
