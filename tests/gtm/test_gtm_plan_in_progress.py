"""Plan shows everything in progress: open pieces no slot made are listed with who started them, the owner, the stage and the next step, and a piece a slot made is never listed twice. Display only."""
from __future__ import annotations

import uuid
from datetime import date

from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from tests.gtm.test_gtm_content_plan_research import BASE, _team, switch_flow


def _piece(owner, **kw) -> Piece:
    return Piece(**{"id": uuid.uuid4(), "kind": "post", "title": "A LinkedIn post", "channel": "LinkedIn company page", "body": "Text", "status": "draft", "author_id": owner, "owner_id": owner, "created_by_id": owner, **kw})


async def test_open_pieces_no_slot_made_are_listed_with_who_stage_and_next_step(api, db_session):
    raghav, *_ = await _team(db_session)
    loose, slotted, posted = _piece(raghav[0]), _piece(raghav[0], title="From a slot"), _piece(raghav[0], title="Live", status="posted")
    db_session.add_all([loose, slotted, posted])
    await db_session.flush()
    db_session.add(Run(id=uuid.uuid4(), sequence_id=None, channel_key="blog articles", slot_state="triggered", period_start=date(2026, 12, 8), publish_on=date(2026, 12, 8), piece_id=slotted.id))
    await db_session.commit()
    got = (await api.get(f"{BASE}/slots", headers=raghav[1])).json()["elsewhere"]
    assert [i["title"] for i in got] == ["A LinkedIn post"]  # the slot's own piece and a posted one are not listed
    item = got[0]
    assert item["stage"] == "Draft" and item["channel"] == "LinkedIn company page"
    assert item["owner"] and item["started_by"] == item["owner"]
    assert item["next_action"]


async def test_a_piece_made_by_a_sequence_says_so_when_no_person_made_it(api, db_session):
    raghav, *_ = await _team(db_session)
    piece = _piece(raghav[0])
    piece.created_by_id = None
    db_session.add(piece)
    await db_session.flush()
    db_session.add(PieceEvent(piece_id=piece.id, kind="created", by_id=None, body="Started by the sequence Newsletter"))
    await db_session.commit()
    got = (await api.get(f"{BASE}/slots", headers=raghav[1])).json()["elsewhere"]
    assert got[0]["started_by"] == "the sequence Newsletter"


async def test_a_started_slot_with_its_piece_says_who_started_it_the_owner_and_the_next_step(api, db_session):
    raghav, *_ = await _team(db_session)
    await switch_flow(db_session, "Blog articles", True)
    piece = _piece(raghav[0], title="Blog one", channel="Blog articles")
    db_session.add(piece)
    await db_session.flush()
    db_session.add(Run(id=uuid.uuid4(), sequence_id=None, channel_key="blog articles", slot_state="triggered", period_start=date(2026, 12, 8), publish_on=date(2026, 12, 8), piece_id=piece.id))
    await db_session.commit()
    body = (await api.get(f"{BASE}/slots", headers=raghav[1])).json()
    slot = next(i for i in body["started"] if i["piece_id"] == str(piece.id))
    assert slot["started_by"] and slot["piece_owner"] and slot["next_action"]
    assert body["elsewhere"] == []
