"""Phase 1 consumers for the Content-template fields that were stored but read by nothing. Slice 1: the channel's Voice goes into the draft call as optional input, for a channel on the new flow only. No network, no Studio call: it builds the payload dict."""
from __future__ import annotations

import json

from sqlalchemy import text

from gtm.modules.content_sequences import agent_contract, template_inputs
from gtm.modules.marketing_plan import seed

CHANNEL = "Pillar pages (5)"


async def _channel(db, *, flow: bool, **template):
    await seed.apply(db, dry_run=False)
    setup = {"sections": {"Content template": template}}
    await db.execute(text("UPDATE mp_channel SET new_flow = :f, setup = CAST(:s AS jsonb) WHERE name LIKE 'Pillar pages%'"), {"f": flow, "s": json.dumps(setup)})
    await db.commit()


def _payload():
    return {"request": {"asset_type": "page", "channel": CHANNEL, "theme": "Onboarding"}, "format": "page", "author_voice": None}


async def test_a_new_flow_channels_voice_goes_into_the_draft_input(db_session):
    await _channel(db_session, flow=True, voice="founder")
    payload = _payload()
    await template_inputs.add_to(db_session, payload, CHANNEL, "draft")
    assert (payload["voice_style"], payload["voice_style_label"]) == ("founder", "Founder voice")
    assert (payload["request"]["voice_style"], payload["request"]["voice_style_label"]) == ("founder", "Founder voice")
    assert payload["author_voice"] is None  # the person-based key is not touched


async def test_each_voice_choice_has_its_label(db_session):
    for key, label in {"beacon": "Beacon voice", "founder": "Founder voice", "customer_story": "Customer-story voice"}.items():
        await _channel(db_session, flow=True, voice=key)
        payload = _payload()
        await template_inputs.add_to(db_session, payload, CHANNEL, None)  # no stage given is a draft
        assert payload["voice_style_label"] == label


async def test_a_channel_with_the_new_flow_off_gets_exactly_the_old_payload(db_session):
    await _channel(db_session, flow=False, voice="founder")
    payload, before = _payload(), json.dumps(_payload(), sort_keys=True)
    await template_inputs.add_to(db_session, payload, CHANNEL, "draft")
    assert json.dumps(payload, sort_keys=True) == before


async def test_no_voice_or_an_unknown_voice_adds_nothing(db_session):
    for template in ({}, {"voice": ""}, {"voice": "pirate"}):
        await _channel(db_session, flow=True, **template)
        payload, before = _payload(), json.dumps(_payload(), sort_keys=True)
        await template_inputs.add_to(db_session, payload, CHANNEL, "draft")
        assert json.dumps(payload, sort_keys=True) == before


async def test_package_and_recheck_calls_are_left_alone(db_session):
    await _channel(db_session, flow=True, voice="founder")
    for stage in ("package", "recheck"):
        payload, before = _payload(), json.dumps(_payload(), sort_keys=True)
        await template_inputs.add_to(db_session, payload, CHANNEL, stage)
        assert json.dumps(payload, sort_keys=True) == before


async def test_a_channel_that_is_not_in_the_registry_is_left_alone(db_session):
    await _channel(db_session, flow=True, voice="founder")
    payload, before = _payload(), json.dumps(_payload(), sort_keys=True)
    await template_inputs.add_to(db_session, payload, "No such channel", "draft")
    assert json.dumps(payload, sort_keys=True) == before


def test_the_contract_does_not_require_the_new_inputs():
    rule = agent_contract.contract_for("draft", "piece")
    base = {"request": {"asset_type": "page", "channel": CHANNEL, "theme": "x"}, "format": "page"}
    assert agent_contract.missing_input(rule, base) == []  # an agent that does not read them, and a payload without them, is complete
    assert agent_contract.missing_input(rule, {**base, "voice_style": "founder", "voice_style_label": "Founder voice"}) == []
    assert set(agent_contract.OPTIONAL_INPUTS) == {"voice_style", "voice_style_label"}
    assert not set(agent_contract.OPTIONAL_INPUTS) & set(rule.required)
