"""The package call tells Studio where the approved page goes and what its call-to-action points at: cta (demo_request, the request-a-demo page) and expected_page_url (the Framer slot's live base + the
piece's slug; left out when either is missing). Studio is never called: runs are queued and built by hand."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish_models import PublishSlotRecord
from gtm.modules.content_sequences import agent, package_page, runner
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run


async def _package_call(api, db_session, monkeypatch, *, kind: str, title: str, base: str | None, slug: str | None = None):
    sid, _, owner, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, owner, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=owner, json={"theme": "A page"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=owner)).json()["agent_state"] == "queued"
    piece_id = (await db_session.scalars(select(Piece.id).order_by(Piece.created_at.desc()))).first()
    await db_session.execute(text("UPDATE content_pieces SET kind = :k, title = :t, body = 'Body.', publish_slug = :s WHERE id = :p"), {"k": kind, "t": title, "s": slug, "p": piece_id})
    db_session.add(PublishSlotRecord(key="framer-test", enabled=False, settings={"live_page_base": base} if base else {}))
    await db_session.commit()
    monkeypatch.setattr(package_page, "for_piece", lambda piece: SimpleNamespace(slot="framer-test"))
    slot = await db_session.get(StudioJobSlotRecord, agent.SLOTS["pipeline"])
    package = agent._queue(db_session, await db_session.get(ContentRunRecord, uuid.UUID(run["id"])), agent="pipeline", stage="package", now=datetime(2026, 11, 19), extra={"piece_id": str(piece_id)}, slot=slot)  # type: ignore[arg-type]
    return await agent.build(db_session, package, datetime(2026, 11, 19))


@pytest.mark.parametrize("kind", ["page", "comparison_page", "article"])
async def test_a_page_package_carries_the_demo_cta_and_the_expected_page_url(api, db_session, monkeypatch, kind):
    sent = await _package_call(api, db_session, monkeypatch, kind=kind, title="Loan origination", base="https://www.beacon.li/pillar/", slug="loan-origination")
    assert sent["cta"] == {"route": "demo_request", "destination_url": "https://www.beacon.li/request-a-demo"}
    assert sent["expected_page_url"] == "https://www.beacon.li/pillar/loan-origination"
    assert "llms_txt_section" not in sent  # the CRM stores none


async def test_the_expected_page_url_is_left_out_when_the_base_or_the_slug_is_missing(api, db_session, monkeypatch):
    sent = await _package_call(api, db_session, monkeypatch, kind="page", title="", base=None, slug=None)
    assert sent["cta"]["route"] == "demo_request" and "expected_page_url" not in sent


async def test_a_kind_that_is_not_a_website_page_gets_neither(api, db_session, monkeypatch):
    sent = await _package_call(api, db_session, monkeypatch, kind="newsletter", title="Issue 4", base="https://www.beacon.li/x", slug="issue-4")
    assert "cta" not in sent and "expected_page_url" not in sent
