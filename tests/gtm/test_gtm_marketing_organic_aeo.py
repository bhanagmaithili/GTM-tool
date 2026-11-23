"""AI answers preflight G4, G11, G12: a published page shows the question it answers, its date is the Indian day, and Add to Plan on an ignored gap / Ignore on an in-plan gap answer 409 in plain words."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_organic import common, refusals
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_user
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


async def test_a_finding_fixed_late_in_the_utc_evening_shows_the_indian_day_and_its_website_fix_history_names_the_finding(api, db_session):
    from gtm.modules.content import site_fix
    from gtm.modules.content.models import ContentPieceEventRecord as Event
    from gtm.modules.marketing_plan.audit_models import FindingRecord

    me, mine = await _marketer(db_session)
    _, seo, _, site = await _world(db_session)
    seo.approver_user_id, seo.new_flow = await make_user(db_session, role="marketing_head"), True
    now = utc_now_naive()
    done = FindingRecord(audit_id=site.id, fingerprint="late", title="No meta description", detail="d", asset_ref="beacon.li/blog/ai-agents", status="fixed", flagged=True, closed_at=datetime(2026, 11, 22, 20, 0), first_seen_at=now, last_seen_at=now)
    open_one = FindingRecord(audit_id=site.id, fingerprint="open", title="Title is too long", detail="d", asset_ref="beacon.li/blog/x", first_seen_at=now, last_seen_at=now)
    bare = FindingRecord(audit_id=site.id, fingerprint="bare", title="", detail="d", first_seen_at=now, last_seen_at=now)
    db_session.add_all([done, open_one, bare])
    await db_session.flush()
    shown = next(f for f in (await api.get(f"{URL}/site-audit", headers=mine)).json()["findings"] if f["id"] == str(done.id))
    assert shown["fixed_on"] == "2026-11-23" and shown["note"] == "Fixed on 23 Nov: please check."  # 20:00 UTC on the 22nd is the 23rd in India
    piece = await site_fix.create_from_finding(db_session, open_one.id, me)
    line = (await db_session.scalar(select(Event.body).where(Event.piece_id == piece.id, Event.kind == "created")))
    assert line == "Made from the audit finding: Title is too long (https://beacon.li/blog/x)" and piece.link == "https://beacon.li/blog/x"  # the page is the piece's link too
    plain = await site_fix.create_from_finding(db_session, bare.id, me)
    assert (await db_session.scalar(select(Event.body).where(Event.piece_id == plain.id, Event.kind == "created"))) == "Made from an audit finding."


async def test_the_pieces_of_all_findings_are_read_in_one_query_with_the_same_answer_as_any_piece(db_session):
    from sqlalchemy import event

    from gtm.modules.content import site_fix
    from gtm.modules.marketing_organic import reads_site
    from gtm.modules.marketing_plan.audit_models import FindingRecord

    me, _ = await _marketer(db_session)
    _, seo, _, site = await _world(db_session)
    seo.approver_user_id = await make_user(db_session, role="marketing_head")
    now = utc_now_naive()
    rows = [FindingRecord(audit_id=site.id, fingerprint=f"f{n}", title=f"t{n}", detail="d", asset_ref=f"beacon.li/p{n}", first_seen_at=now, last_seen_at=now) for n in range(20)]
    db_session.add_all(rows)
    await db_session.flush()
    for row in rows[:3]:
        await site_fix.create_from_finding(db_session, row.id, me)
    posted = await site_fix.create_from_finding(db_session, rows[3].id, me)
    posted.status = "posted"  # marked posted by a person: counts
    closed = await site_fix.create_from_finding(db_session, rows[4].id, me)
    await site_fix.close_for_finding(db_session, rows[4].id, "fixed")  # closed by the audit: does not count
    await db_session.flush()
    seen = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else db_session.get_bind()
    event.listen(engine, "before_cursor_execute", lambda conn, cur, statement, *a: seen.append(statement) if "content_pieces" in statement else None)
    one = await reads_site._pieces(db_session, rows[:1])
    few = len([s for s in seen])
    seen.clear()
    many = await reads_site._pieces(db_session, rows)
    assert len(seen) == few == 1  # the same single query for 1 finding or 20
    for row in rows:
        want = await site_fix.any_piece(db_session, row.id)
        assert many.get(row.id) == (want.id if want else None), row.title
    assert many.get(rows[4].id) is None and many[rows[3].id] == posted.id and len(many) == 4 and one == {rows[0].id: many[rows[0].id]} and closed.id not in many.values()
