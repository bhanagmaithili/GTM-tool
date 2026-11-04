"""Signado's webhook (spec 14.4): signed calls, every delivery kept as it came, any shape of lead, and Annie's Add as account."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.watchtower import signado_fields, signado_hook, triage
from gtm.modules.watchtower.models import SignadoDeliveryRecord
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, NotFound
from tests.gtm.factories import make_account

NOW = datetime(2026, 11, 3, 12, 0)
SECRET = "whsec-test"
PATH = "/api/v1/signals/webhook/signado"


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setattr(get_settings(), "signado_webhook_secret", SECRET)


@pytest.fixture
async def v1_api(db_session):
    """The /api/v1 routes, on the test's own session: the webhook is one."""
    import httpx

    from app.database import get_session
    from app.main import app

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_session, None)


def signed(raw: bytes, *, form: str = "hex") -> str:
    digest = hmac.new(SECRET.encode(), raw, hashlib.sha256).digest()
    return {"hex": digest.hex(), "HEX": digest.hex().upper(), "base64": base64.b64encode(digest).decode(), "prefixed": f"sha256={digest.hex()}"}[form]


def lead(**fields: Any) -> dict[str, Any]:
    return {"id": "L1", "name": "Jane Doe", "linkedin_url": "https://www.linkedin.com/in/jane-doe", "company": "NewCo", "domain": "newco.io", "engagement_type": "comment", "source": "Rocketlane", "post_url": "https://www.linkedin.com/feed/update/1", **fields}


async def deliveries(session) -> list[SignadoDeliveryRecord]:
    return list((await session.scalars(select(SignadoDeliveryRecord).order_by(SignadoDeliveryRecord.received_at).execution_options(populate_existing=True))).all())


async def signals(session) -> list[IntentSignalRecord]:
    return list((await session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.source == "signado").execution_options(populate_existing=True))).all())


@pytest.mark.parametrize("form", ["hex", "HEX", "base64", "prefixed"])
def test_the_signature_is_checked_in_any_encoding(form):
    raw = b'{"leads": []}'
    assert signado_hook.verify(raw, signed(raw, form=form), SECRET)
    assert not signado_hook.verify(raw + b" ", signed(raw, form=form), SECRET)
    assert not signado_hook.verify(raw, signed(raw, form=form), None)  # No secret on the server: nothing passes.


async def test_a_signed_call_is_kept_and_taken_in_and_a_bad_one_is_refused_but_logged(v1_api, db_session):
    raw = json.dumps({"event": "Warm leads batch ready", "leads": [lead()]}).encode()
    good = await v1_api.post(PATH, content=raw, headers={"x-signado-signature": signed(raw), "content-type": "application/json"})
    assert good.status_code == 200 and good.json()["stored"] == 1 and good.json()["event"] == signado_hook.BATCH
    bad = await v1_api.post(PATH, content=raw, headers={"x-signado-signature": "sha256=" + "0" * 64})
    missing = await v1_api.post(PATH, content=raw)
    assert (bad.status_code, missing.status_code) == (401, 401)
    kept = await deliveries(db_session)
    assert [(row.verified, row.stored, row.body is not None) for row in kept] == [("signature", 1, True), ("bad_signature", 0, False), ("no_signature", 0, False)]
    assert "x-signado-signature" not in kept[0].headers and kept[1].size == len(raw)
    # The old shared-secret header still works.
    old = await v1_api.post(PATH, json=lead(id="L2"), headers={"x-beacon-webhook-secret": SECRET})
    assert old.status_code == 200 and old.json()["stored"] == 1


async def test_campaigns_and_unknown_events_are_kept_and_nothing_more(db_session):
    for body in ({"event": "Campaign generated", "campaign": {"name": "Q4"}}, {"event_type": "something.new", "leads": [lead()]}):
        raw = json.dumps(body).encode()
        received = await signado_hook.receive(db_session, raw, {"x-signado-signature": signed(raw)}, NOW)
        assert received.status == 200 and received.result["stored"] == 0
    raw = json.dumps({"event": "warm leads sent manually", "leads": [lead()]}).encode()
    assert (await signado_hook.receive(db_session, raw, {"x-signado-signature": signed(raw)}, NOW)).result["stored"] == 1
    assert [row.event for row in await deliveries(db_session)] == [signado_hook.CAMPAIGN, "something_new", signado_hook.MANUAL]


async def test_a_nested_lead_is_read_with_signados_score_and_why_they_fit(db_session):
    nested = {
        "person": {"full_name": "Asha Rao", "linkedin_url": "https://www.linkedin.com/in/asha-rao", "current_role": "VP Professional Services", "location": "Austin, Texas, United States"},
        "company": {"name": "Orbit Labs", "domain": "orbitlabs.com", "linkedin_url": "https://www.linkedin.com/company/orbit-labs"},
        "post": {"url": "https://www.linkedin.com/feed/update/77", "text": "Our implementation backlog keeps growing", "author": {"name": "Rocketlane", "linkedin_url": "https://www.linkedin.com/company/rocketlane"}},
        "source": "Commented · Rocketlane", "ai_score": 82, "why_they_fit": "Runs PS at a SaaS company with long onboarding", "last_engaged": "2026-11-02",
    }
    raw = json.dumps({"event": "warm_leads_batch_ready", "data": {"leads": [nested]}}).encode()
    await signado_hook.receive(db_session, raw, {"x-signado-signature": signed(raw)}, NOW)
    [row] = await signals(db_session)
    assert (row.person, row.title, row.company_name, row.domain, row.type, row.source_url) == ("Asha Rao", "VP Professional Services", "Orbit Labs", "orbitlabs.com", "comment", "https://www.linkedin.com/feed/update/77")
    assert row.detail == "Our implementation backlog keeps growing" and row.date == "2026-11-02" and row.monitor == "Rocketlane"
    assert row.extra["ai_score"] == 82 and row.extra["fit_reason"].startswith("Runs PS") and row.extra["author"] == "Rocketlane" and row.extra["location"].startswith("Austin")


async def test_a_lead_with_no_person_and_no_company_is_counted_not_stored(db_session):
    raw = json.dumps({"leads": [{"ai_score": 40}, lead()]}).encode()
    result = (await signado_hook.receive(db_session, raw, {"x-signado-signature": signed(raw)}, NOW)).result
    assert (result["received"], result["stored"], result["needs_mapping"]) == (2, 1, 1)
    assert (await deliveries(db_session))[0].needs_mapping == 1


async def test_a_lead_at_an_account_we_have_goes_on_it_even_when_unwatched(db_session):
    account = await make_account(db_session, name="NewCo", domain="newco.io")
    raw = json.dumps([lead()]).encode()
    await signado_hook.receive(db_session, raw, {"x-signado-signature": signed(raw)}, NOW)
    [row] = await signals(db_session)
    assert (row.triage, row.company_id) == (None, account)


async def test_add_as_account_moves_the_candidate_onto_it_and_refuses_do_not_target(db_session):
    raw = json.dumps([lead(), lead(id="L2", name="Raj")]).encode()
    await signado_hook.receive(db_session, raw, {"x-signado-signature": signed(raw)}, NOW)
    first = (await signals(db_session))[0]
    with pytest.raises(NotFound, match=triage.NOT_IN_CRM):
        await triage.attach(db_session, first.id, NOW)
    account = await make_account(db_session, name="NewCo", domain="newco.io")  # Added the usual way, from Account Sourcing.
    moved = await triage.attach(db_session, first.id, NOW)
    assert (moved.account_id, moved.moved) == (account, 2)
    assert {(row.triage, row.company_id) for row in await signals(db_session)} == {(None, account)}

    raw = json.dumps([lead(id="L3", company="Blocked", domain="blocked.io")]).encode()
    await signado_hook.receive(db_session, raw, {"x-signado-signature": signed(raw)}, NOW)
    blocked = next(row for row in await signals(db_session) if row.domain == "blocked.io")
    await make_account(db_session, name="Blocked", domain="blocked.io", disposition="do_not_target")
    with pytest.raises(Conflict, match="do not target"):
        await triage.attach(db_session, blocked.id, NOW)


async def test_a_mapping_fix_replays_what_was_kept_and_the_dry_run_changes_nothing(db_session, monkeypatch):
    from gtm.tools import signado_replay

    raw = json.dumps({"leads": [{"handle": "Jane Doe", "post_url": "https://www.linkedin.com/feed/update/5"}]}).encode()
    await signado_hook.receive(db_session, raw, {"x-signado-signature": signed(raw)}, NOW)
    assert await signals(db_session) == []
    monkeypatch.setitem(signado_fields._ALIASES, "person", (*signado_fields._ALIASES["person"], "handle"))
    said = await signado_replay.run(db_session, NOW - timedelta(days=1), apply=False)
    assert "1 leads: 1 new" in said[1]
    await db_session.rollback()
    assert await signals(db_session) == []
    await signado_replay.run(db_session, NOW - timedelta(days=1), apply=True)
    await db_session.commit()
    assert [row.person for row in await signals(db_session)] == ["Jane Doe"]
    assert ((await deliveries(db_session))[0].stored, (await deliveries(db_session))[0].needs_mapping) == (1, 0)


async def test_deliveries_go_after_90_days_and_settings_say_what_went_wrong(db_session):
    raw = b'{"leads": []}'
    await signado_hook.receive(db_session, raw, {"x-signado-signature": signed(raw)}, NOW - timedelta(days=91))
    await signado_hook.receive(db_session, raw, {"x-signado-signature": "nope"}, NOW)
    assert [row.received_at for row in await deliveries(db_session)] == [NOW]
    shown = await signado_hook.status(db_session, NOW)
    assert shown.last_at == NOW and "signature didn't match" in shown.problem
