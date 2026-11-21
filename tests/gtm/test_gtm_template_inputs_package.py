"""Byline and call-to-action link on the PACKAGE call (Phase 1 consumers). The piece's own byline person and call to action win; the channel's setting is only the default; a channel not on the new flow is untouched. No network."""
from __future__ import annotations

import json
from types import SimpleNamespace

from sqlalchemy import text

from gtm.modules.content_sequences import template_inputs
from gtm.modules.marketing_plan import seed
from tests.gtm.factories import make_user

CHANNEL = "Pillar pages (5)"


async def _channel(db, *, flow: bool = True, **template):
    await seed.apply(db, dry_run=False)
    await db.execute(text("UPDATE mp_channel SET new_flow = :f, setup = CAST(:s AS jsonb) WHERE name LIKE 'Pillar pages%'"), {"f": flow, "s": json.dumps({"sections": {"Content template": template}})})
    await db.commit()


def _piece(**own):
    return SimpleNamespace(**{"channel": CHANNEL, "author_id": None, "byline_id": None, "cta_text": None, "cta_route": None, **own})


def _payload():
    return {"cta": {"route": "demo_request", "destination_url": "https://www.beacon.li/request-a-demo"}, "piece": {"title": "T"}}


async def test_the_channels_byline_and_link_are_the_default(db_session):
    author = await make_user(db_session, name="Asha Rao")
    await _channel(db_session, byline="author", cta_link="https://www.beacon.li/guides/onboarding")
    payload = _payload()
    await template_inputs.add_to_package(db_session, payload, _piece(author_id=author))
    assert payload["byline"] == {"kind": "author", "label": "The author", "name": "Asha Rao"}
    assert payload["cta"] == {"route": "custom", "destination_url": "https://www.beacon.li/guides/onboarding"}


async def test_the_pieces_own_byline_person_and_call_to_action_win(db_session):
    author, founder = await make_user(db_session, name="Asha Rao"), await make_user(db_session, name="Founder One")
    await _channel(db_session, byline="author", cta_link="https://www.beacon.li/guides/onboarding")
    payload = _payload()
    await template_inputs.add_to_package(db_session, payload, _piece(author_id=author, byline_id=founder, cta_text="Book a demo", cta_route="https://www.beacon.li/contact-us"))
    assert payload["byline"]["name"] == "Founder One"
    assert payload["cta"] == {"route": "custom", "destination_url": "https://www.beacon.li/contact-us", "text": "Book a demo"}
    named = _payload()
    await template_inputs.add_to_package(db_session, named, _piece(cta_route="demo_request"))
    assert named["cta"]["route"] == "demo_request" and named["cta"]["destination_url"] == "https://www.beacon.li/request-a-demo"  # a route name the piece chose keeps its known destination


async def test_a_company_byline_names_the_company_and_a_founder_byline_names_nobody_on_its_own(db_session):
    await _channel(db_session, byline="company")
    payload = _payload()
    await template_inputs.add_to_package(db_session, payload, _piece())
    assert payload["byline"] == {"kind": "company", "label": "The company", "name": "Beacon"}
    await _channel(db_session, byline="founder")
    payload = _payload()
    await template_inputs.add_to_package(db_session, payload, _piece())
    assert payload["byline"] == {"kind": "founder", "label": "A founder", "name": None}


async def test_a_link_that_is_not_a_web_address_is_ignored_and_nothing_set_adds_nothing(db_session):
    await _channel(db_session, cta_link="javascript:alert(1)")
    payload, before = _payload(), json.dumps(_payload(), sort_keys=True)
    await template_inputs.add_to_package(db_session, payload, _piece())
    assert json.dumps(payload, sort_keys=True) == before  # no byline set, no usable link: the call is as it was


async def test_a_channel_not_on_the_new_flow_is_untouched(db_session):
    author = await make_user(db_session, name="Asha Rao")
    await _channel(db_session, flow=False, byline="company", cta_link="https://www.beacon.li/guides/onboarding")
    payload, before = _payload(), json.dumps(_payload(), sort_keys=True)
    await template_inputs.add_to_package(db_session, payload, _piece(author_id=author, cta_text="x", cta_route="https://x.example"))
    assert json.dumps(payload, sort_keys=True) == before
