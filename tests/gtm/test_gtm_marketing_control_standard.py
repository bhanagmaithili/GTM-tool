"""The Standard strip: Rakesh's 7 points per channel, read from the CRM. A bare channel meets none; a set-up one shows what the CRM can prove; publish and status are 'not built'."""
from __future__ import annotations

import uuid
from datetime import date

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
    assert states == {"start": "no", "inputs": "no", "draft": "no", "chain": "no", "publish": "not_built", "status": "not_built", "measure": "no"}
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
    standard = _channel((await api.get(f"{BASE}/motions/be-found", headers=ceo)).json())["standard"]
    states = {p["key"]: p["state"] for p in standard["points"]}
    assert states == {"start": "yes", "inputs": "yes", "draft": "yes", "chain": "yes", "publish": "not_built", "status": "not_built", "measure": "yes"} and standard["ticks"] == 5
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
