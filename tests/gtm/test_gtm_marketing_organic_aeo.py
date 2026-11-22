"""AI answers preflight G4, G11, G12: a published page shows the question it answers, its date is the Indian day, and Add to Plan on an ignored gap / Ignore on an in-plan gap answer 409 in plain words."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_organic import common, refusals
from tests.gtm.test_gtm_content_addable_channels import _set_up
from tests.gtm.test_gtm_marketing_organic_reads import URL
from tests.gtm.test_gtm_marketing_organic_realshape import GAP_ANSWER, _apply
from tests.gtm.test_gtm_marketing_organic_writes import _marketer, _world
from gtm.modules.marketing_plan import audits_in_ai_answers as monitor


async def test_a_published_page_shows_the_question_it_answers_and_its_day_in_india(api, db_session):
    me, mine = await _marketer(db_session)
    ai, _, audit, _ = await _world(db_session)
    gap = (await _apply(db_session, audit, me, monitor.normalise_output(GAP_ANSWER)))[0]
    db_session.add_all([Piece(id=uuid.uuid4(), kind="article", title="Speeding up implementations", channel=ai.name, status="posted", posted_at=datetime(2026, 11, 22, 21, 0), finding_id=gap.id),
                        Piece(id=uuid.uuid4(), kind="article", title="Old page", channel=ai.name, status="posted", posted_at=datetime(2026, 11, 18, 10, 0))])
    await db_session.flush()
    made, old = (await api.get(f"{URL}/ai-answers", headers=mine)).json()["published"]
    assert made["question"] == "How do I speed up enterprise SaaS implementations?" and made["gap_id"] == str(gap.id)
    assert made["published_on"] == "2026-11-23"  # 21:00 UTC on the 22nd is the 23rd in India
    assert made["cited_since"] is None and made["tracked"] is False  # nothing says it was cited: 'Not tracked yet', never a made-up date
    assert old["question"] is None and old["published_on"] == "2026-11-18"
    assert common.ist_day(datetime(2026, 11, 22, 18, 29)) == date(2026, 11, 22) and common.ist_day(datetime(2026, 11, 22, 18, 30)) == date(2026, 11, 23) and common.ist_day(None) is None


async def test_add_to_plan_on_an_ignored_gap_and_ignore_on_an_in_plan_gap_answer_in_plain_words(api, db_session):
    me, mine = await _marketer(db_session)
    ai, _, audit, _ = await _world(db_session)
    await _set_up(db_session, "AI answers", me)
    gap = (await _apply(db_session, audit, me, monitor.normalise_output(GAP_ANSWER)))[0]
    await db_session.flush()
    await api.post(f"{URL}/gaps/{gap.id}/ignore", headers=mine)
    refused = await api.post(f"{URL}/gaps/{gap.id}/add-to-plan", headers=mine)
    assert refused.status_code == 409 and refused.json()["detail"] == "Not added: this gap is ignored. Reopen it first."
    await api.post(f"{URL}/gaps/{gap.id}/reopen", headers=mine)
    slot = (await api.post(f"{URL}/gaps/{gap.id}/add-to-plan", headers=mine)).json()
    no = await api.post(f"{URL}/gaps/{gap.id}/ignore", headers=mine)
    assert no.status_code == 409 and no.json()["detail"] == refusals.not_ignored_in_plan(date.fromisoformat(slot["slot_date"]))
    assert no.json()["detail"].startswith("Not ignored: this gap is already in Plan (slot ") and no.json()["detail"].endswith("). Open the slot instead.")
    assert (await db_session.scalar(select(type(gap).status).where(type(gap).id == gap.id))) == "open"  # nothing changed
