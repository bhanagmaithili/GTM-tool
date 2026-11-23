"""The gap a piece closes (AI answers): the piece shows the question, engine, who is cited instead and since when; a Website fix, a piece with no finding and a piece whose finding is gone show none; a list reads its gaps in one query."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete, event

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_plan import audits_in_ai_answers as monitor
from gtm.modules.marketing_plan.audit_models import FindingRecord
from tests.gtm.test_gtm_marketing_organic_realshape import GAP_ANSWER, SITE_ANSWER, _apply
from tests.gtm.test_gtm_marketing_organic_writes import _marketer, _world

LIST = "/api/v2/content-pieces?scope=all"


def _piece(title, finding=None, channel="AI answers (AEO)"):
    return Piece(id=uuid.uuid4(), kind="article", title=title, channel=channel, status="draft", finding_id=finding)


async def test_a_piece_shows_the_gap_it_closes_and_the_others_show_none(api, db_session):
    me, mine = await _marketer(db_session)
    _, _, ai_audit, site = await _world(db_session)
    gap = (await _apply(db_session, ai_audit, me, monitor.normalise_output(GAP_ANSWER)))[0]
    gap.first_seen_at = datetime(2026, 11, 8, 20, 0)  # 20:00 UTC = the 9th in India
    gap.last_seen_at = datetime(2026, 11, 22, 9, 0)
    site_finding = (await _apply(db_session, site, me, SITE_ANSWER))[0]
    db_session.add_all([_piece("closes a gap", gap.id), _piece("website fix", site_finding.id, "Technical SEO and site fixes"), _piece("no finding")])
    await db_session.flush()
    rows = {r["title"]: r for r in (await api.get(LIST, headers=mine)).json()}
    assert rows["closes a gap"]["gap"] == {"id": str(gap.id), "question": "How do I speed up enterprise SaaS implementations?", "engine": "ChatGPT", "cited_instead": ["Whatfix", "Pendo"], "first_seen": "2026-11-09", "seen_weeks": 2, "url": "/marketing/organic/ai-answers"}
    assert rows["website fix"]["gap"] is None and rows["no finding"]["gap"] is None  # a Website fix keeps its own finding panel


async def test_a_list_of_three_pieces_reads_its_gaps_in_one_query_and_a_piece_whose_finding_is_gone_shows_none(api, db_session):
    me, mine = await _marketer(db_session)
    _, _, ai_audit, _ = await _world(db_session)
    many = {"findings": [{**GAP_ANSWER["findings"][0], "prompt": f"question {n}", "title": f"question {n}"} for n in range(3)], "summary": "3 gaps", "complete": False}
    gaps = await _apply(db_session, ai_audit, me, monitor.normalise_output(many))
    gap = gaps[0]
    db_session.add_all([_piece("a", gaps[0].id), _piece("b", gaps[1].id), _piece("c")])
    await db_session.flush()
    seen = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else db_session.get_bind()
    event.listen(engine, "before_cursor_execute", lambda conn, cur, statement, *a: seen.append(statement) if "FROM mp_finding" in statement else None)
    rows = (await api.get(LIST, headers=mine)).json()
    assert len([s for s in seen if "mp_audit " in s or "mp_audit\n" in s or "JOIN mp_audit" in s]) == 1 and all(r["gap"] for r in rows if r["title"] in ("a", "b"))
    await db_session.execute(delete(FindingRecord).where(FindingRecord.id == gap.id))  # the finding is gone
    await db_session.flush()
    after = {r["title"]: r["gap"] for r in (await api.get(LIST, headers=mine)).json()}
    assert after["a"] is None and after["b"] is not None and after["c"] is None  # the piece whose finding is gone shows none, the others are unchanged
