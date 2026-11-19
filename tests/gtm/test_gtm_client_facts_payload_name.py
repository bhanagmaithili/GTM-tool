"""Approved facts (P-27): when a piece's account has only anonymised facts, the customer's name goes nowhere in what Studio receives: not in the facts, not in accounts, not in the theme,
notes or title, and not in the package call. Studio is never called: runs are only queued and built."""
from __future__ import annotations

import json

import pytest
import uuid
from datetime import date, datetime

from sqlalchemy import select, text

from gtm.modules.client_facts import anonymise
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import agent, pipeline, runner
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.factories import make_account, make_deal
from tests.gtm.test_gtm_client_facts import SOURCE, URL, _marketer
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run

NAME = "Keka HR Technologies"


async def _fact(api, mine, theirs, account, *, named: bool, claim: str) -> str:
    made = await api.post(URL, headers=mine, json={"account_id": str(account), "claim": claim, "value": "4 weeks", "source_url": f"{SOURCE}/x", "named": named})
    assert made.status_code == 201, made.text
    assert (await api.post(f"{URL}/{made.json()['id']}/approve", headers=theirs)).status_code == 200
    return made.json()["id"]


async def test_a_payload_with_only_anonymised_facts_has_the_customer_name_nowhere(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name=NAME)
    await make_deal(db_session, account, stage="closed_won")  # a piece's own account must be a customer
    fid = await _fact(api, mine, theirs, account, named=False, claim="A mid-size HRTech cut setup from 10 to 4 weeks")
    made = await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Keka's story", "account_id": str(account), "fact_ids": [fid]})
    assert made.status_code == 201, made.text
    piece = await db_session.get(Piece, made.json()["id"])
    got = await pipeline.payload(db_session, piece, asset_type="page", channel=None, program=None, theme="Why Keka HR switched", notes="Ask the Keka team for a quote", requested_by="Harika")
    assert "keka" not in json.dumps(got).lower()
    assert got["accounts"] == [{"id": str(account), "name": anonymise.GENERIC}]
    assert len(got["approved_facts"]) == 1 and got["request"]["theme"] == "Why a customer switched" and got["notes"] == "Ask the a customer team for a quote"


async def test_a_named_fact_keeps_the_account_name_because_the_customer_agreed_to_it(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    account = await make_account(db_session, name=NAME)
    await make_deal(db_session, account, stage="closed_won")
    hidden = await _fact(api, mine, theirs, account, named=False, claim="A mid-size HRTech cut setup")
    shown = await _fact(api, mine, theirs, account, named=True, claim="Keka went live in 4 weeks")
    piece = await db_session.get(Piece, (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Pillar", "account_id": str(account), "fact_ids": [hidden, shown]})).json()["id"])
    got = await pipeline.payload(db_session, piece, asset_type="page", channel=None, program=None, theme="Keka", notes=None)
    assert got["accounts"][0]["name"] == NAME and got["request"]["theme"] == "Keka"
    assert len(got["approved_facts"]) == 2 and "keka" not in json.dumps([f for f in got["approved_facts"] if f["fact_id"] == hidden]).lower()


async def test_the_draft_call_and_the_package_call_never_name_an_anonymised_customer(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    sid, _, owner, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, owner, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=owner, json={"theme": "Why Keka HR switched", "notes": "Keka asked for 4 weeks"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=owner)).json()["agent_state"] == "queued"
    account = await make_account(db_session, name=NAME)
    await _fact(api, mine, theirs, account, named=False, claim="A mid-size HRTech cut setup from 10 to 4 weeks")
    piece_id = (await db_session.scalars(select(Piece.id).order_by(Piece.created_at.desc()))).first()
    await db_session.execute(text("UPDATE content_pieces SET account_id = :a, title = 'Keka HR story', body = 'Keka HR cut setup to 4 weeks.' WHERE id = :p"), {"a": account, "p": piece_id})
    await db_session.commit()
    draft = (await db_session.scalars(select(StudioRunRecord))).one()
    piece = await db_session.get(Piece, piece_id)
    slot = await db_session.get(StudioJobSlotRecord, agent.SLOTS["pipeline"])
    package = agent._queue(db_session, await db_session.get(ContentRunRecord, uuid.UUID(run["id"])), agent="pipeline", stage="package", now=datetime(2026, 11, 19), extra={"piece_id": str(piece.id)}, slot=slot)  # type: ignore[arg-type]
    for studio in (draft, package):
        studio.request = {**studio.request, "piece_id": str(piece.id)}
        sent = await agent.build(db_session, studio, datetime(2026, 11, 19))
        assert "keka" not in json.dumps(sent).lower(), studio.request["stage"]
        assert isinstance(studio.request["client_labels"], list) and "keka" not in json.dumps(studio.request).lower()  # the labels logged with the run never carry the real name
    assert sent["piece"]["body"] == "a customer cut setup to 4 weeks."


@pytest.mark.parametrize("kind,has_spec", [("video", True), ("article", True), ("listing", True), ("newsletter", False)])
async def test_a_package_call_carries_the_kinds_payload_spec_and_utm_rules_and_a_videos_is_private(api, db_session, kind, has_spec):
    sid, _, owner, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, owner, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=owner, json={"theme": "A walk"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=owner)).json()["agent_state"] == "queued"
    piece_id = (await db_session.scalars(select(Piece.id).order_by(Piece.created_at.desc()))).first()
    await db_session.execute(text("UPDATE content_pieces SET kind = :k, title = 'A walk', body = 'Script.' WHERE id = :p"), {"k": kind, "p": piece_id})
    await db_session.commit()
    slot = await db_session.get(StudioJobSlotRecord, agent.SLOTS["pipeline"])
    package = agent._queue(db_session, await db_session.get(ContentRunRecord, uuid.UUID(run["id"])), agent="pipeline", stage="package", now=datetime(2026, 11, 19), extra={"piece_id": str(piece_id)}, slot=slot)  # type: ignore[arg-type]
    sent = await agent.build(db_session, package, datetime(2026, 11, 19))
    assert ("payload_spec" in sent) is has_spec
    rules = sent["utm_rules"]
    assert set(rules) == {"source_by_channel", "medium_by_channel", "campaign_pattern", "content_pattern"} and rules["content_pattern"] == "{slug}" and rules["campaign_pattern"].endswith("-202611-{slug}")
    (channel,) = rules["source_by_channel"]
    assert rules["medium_by_channel"].keys() == {channel} and f"-{channel}-202611-" in rules["campaign_pattern"]
    if kind == "video":
        assert sent["payload_spec"]["youtube"]["privacy"] == "private" and set(sent["payload_spec"]["youtube"]) == {"title", "description", "chapters", "tags", "privacy"}
        assert list(rules["source_by_channel"].values()) == ["youtube"] and list(rules["medium_by_channel"].values()) == ["video"]
    elif has_spec:
        key = "article" if kind == "article" else "page"
        assert set(sent["payload_spec"]) == {key} and {"meta_title", "meta_description", "json_ld", "faq", "tracked_links", "body_html"} <= set(sent["payload_spec"][key])
        assert "APPROVED" in sent["payload_spec"][key]["body_html"] and "payload.body" in sent["payload_spec"][key]["body_html"]  # says it is the approved body and where it is returned
        assert "content_pattern" in sent["payload_spec"][key]["tracked_links"][0]["utm_content"]  # utm_content is told how to be filled
        assert list(rules["source_by_channel"].values()) == (["blog"] if kind == "article" else ["website"])
