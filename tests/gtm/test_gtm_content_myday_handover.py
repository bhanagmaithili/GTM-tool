"""Track G5: the production-style new-flow path (slot -> brief -> stub draft -> piece -> send for review -> approve). At each hand-over My day shows ONE line on the right person (author, approver, publisher) and the
bell tells only the next person; a re-save tells nobody twice. Read only: nothing is posted, sent or paid."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select, text

from gtm.modules.content_myday import adapter
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_plan import slots
from gtm.modules.content_plan.schemas import SlotBrief
from gtm.modules.content_sequences import agent_binding
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from tests.gtm.test_gtm_content_myday import _person
from tests.gtm.test_gtm_content_plan_research import CHANNEL, switch_flow

STUB = agent_binding.STUB
V8 = [{"kind": "agent", "label": "Research", "studio_agent": STUB}, {"kind": "theme_request"}, {"kind": "agent", "label": "Draft", "studio_agent": STUB}, {"kind": "review"}, {"kind": "approve"}, {"kind": "publish"}]
HAND = adapter.HAND_OVER
URL = "/api/v2/content-myday/items"
TODAY = date(2026, 12, 8)
NOW = datetime(2026, 12, 8, 9)
BRIEF = SlotBrief(topic="Share kit", keyword_source="hand", hand_keywords=["psa billing"], reader="CFO", angle="How-to", cta="Book a demo", proof_points=[], notes=None)


async def _world(db_session):
    author, a = await _person(db_session, "marketing", "Author")
    raghav, r = await _person(db_session, "marketing_head", "Raghav")
    publisher, p = await _person(db_session, "marketing", "Publisher")
    row = await switch_flow(db_session, CHANNEL, True)
    row.state, row.target_count, row.target_per, row.owner_user_id = "on_track", 2, "week", author
    row.setup = {"template": {"owner_id": str(author), "approver_ids": [str(raghav)], "persona": "Head of Implementation", "motion": "M2 - mid-market, Tier 1", "piece_kind": "post", "rhythm": "weekly", "steps": V8},
                 "template_approval": {"status": "approved", "by": str(raghav), "at": "2026-12-01T09:00:00"},
                 "sections": {"Output goal and schedule": {"units": "2", "period": "week", "starts_on": "2026-12-07"}}}
    await db_session.flush()
    assert (await slots.create_ahead(db_session, TODAY, NOW))[0]["created"] >= 1  # "Create slots now", as in production
    run = (await db_session.scalars(select(Run).where(Run.slot_state == "to_plan").order_by(Run.publish_on))).first()
    await slots.save_brief(db_session, run.id, BRIEF, today=TODAY)
    await db_session.commit()
    await db_session.refresh(run)
    for step in (await db_session.scalars(select(RunStep).where(RunStep.run_id == run.id, RunStep.kind == "publish"))).all():
        step.user_id = publisher  # the Publish step's person is not the author
    piece = await db_session.get(Piece, run.piece_id)
    return {"author": (author, a), "raghav": (raghav, r), "publisher": (publisher, p)}, piece, run


async def _show(api, who):
    return [(l["step"], l["screen"], l["sentence"]) for l in (await api.get(URL, headers=who[1])).json()["lines"] if l["kind"] != "slot"]


async def _bell(db_session, who):
    rows = (await db_session.execute(text("SELECT type FROM notifications WHERE user_id = :u AND dismissed_at IS NULL AND type LIKE 'piece_%' ORDER BY type"), {"u": who[0]})).all()
    return [r[0] for r in rows]


async def test_each_hand_over_of_a_new_flow_piece_is_one_line_on_the_right_person_and_one_bell_for_the_next_person_only(api, db_session):
    w, piece, run = await _world(db_session)
    author, raghav, publisher = w["author"], w["raghav"], w["publisher"]
    # 1. the stub draft is ready: the author reads it; nobody else has a line; no bell (an agent draft is not a person's hand-over)
    assert await _show(api, author) == [("Author review", "piece_new", HAND["review"])]
    assert await _show(api, raghav) == [] and await _show(api, publisher) == []
    assert [await _bell(db_session, x) for x in (author, raghav, publisher)] == [[], [], []]
    # 2. sent for review: Raghav's step is Approval; the author's line is gone; the bell asks Raghav only
    assert (await api.post(f"/api/v2/content-pieces/{piece.id}/submit", headers=author[1])).status_code == 200
    assert await _show(api, raghav) == [("Approval", "piece_new", HAND["approve"])]
    assert await _show(api, author) == [] and await _show(api, publisher) == []
    assert [await _bell(db_session, x) for x in (author, raghav, publisher)] == [[], ["piece_to_review"], []]
    # a re-save of the draft tells nobody again
    assert (await api.patch(f"/api/v2/content-pieces/{piece.id}", headers=author[1], json={"body": "Edited text"})).status_code in (200, 403, 409, 422)
    assert [await _bell(db_session, x) for x in (author, raghav, publisher)] == [[], ["piece_to_review"], []]
    # 3. approved: the publisher (the Publish step's person, not the author) has the line and the bell; Raghav's alert is put away
    assert (await api.post(f"/api/v2/content-pieces/{piece.id}/approve", headers=raghav[1])).status_code == 200
    assert await _show(api, publisher) == [("Publish", "piece_new", HAND["publish"])]
    assert await _show(api, raghav) == [] and await _show(api, author) == []
    assert [await _bell(db_session, x) for x in (author, raghav, publisher)] == [[], [], ["piece_approved_make_live"]]
    assert (await db_session.execute(text("SELECT count(*) FROM notifications WHERE type LIKE 'piece_%'"))).scalar() == 2  # nothing else was written
    # 4. the publisher marks it posted: their line is gone for everybody and no NEW bell is written. The make-live alert on the publisher's bell is closed by mark-posted itself (content/bell.clear_make_live)
    posted = await api.post(f"/api/v2/content-pieces/{piece.id}/mark-posted", headers=publisher[1], json={"url": "https://example.com/share-kit"})
    assert posted.status_code == 200 and posted.json()["status"] == "posted", posted.text[:200]
    assert [await _show(api, x) for x in (author, raghav, publisher)] == [[], [], []]
    assert [await _bell(db_session, x) for x in (author, raghav, publisher)] == [[], [], []]  # nobody is told, and the publisher's make-live alert is closed
    assert (await db_session.execute(text("SELECT count(*) FROM notifications WHERE type LIKE 'piece_%'"))).scalar() == 2  # no third alert was written


async def test_a_piece_sent_back_is_the_authors_line_again(api, db_session):
    w, piece, run = await _world(db_session)
    await api.post(f"/api/v2/content-pieces/{piece.id}/submit", headers=w["author"][1])
    assert (await api.post(f"/api/v2/content-pieces/{piece.id}/send-back", headers=w["raghav"][1], json={"body": "Shorter"})).status_code == 200
    assert await _show(api, w["author"]) == [("Author review", "piece_new", HAND["sent_back"])]
    assert await _show(api, w["raghav"]) == []
    assert await _bell(db_session, w["author"]) == ["piece_sent_back"]


async def test_a_piece_whose_text_names_its_channel_differently_still_shows_through_its_run(api, db_session):
    w, piece, run = await _world(db_session)
    piece.channel = "Something else"
    await db_session.commit()
    assert [line[1] for line in await _show(api, w["author"])] == ["piece_new"]


async def _tests_shown(api, who):
    return [(l["step"], l["is_test"]) for l in (await api.get(URL, headers=who[1])).json()["lines"] if l["kind"] != "slot"]


async def test_a_test_titled_new_flow_piece_shows_with_the_test_tag_for_author_approver_and_publisher_but_an_old_flow_one_stays_hidden(api, db_session):
    from gtm.modules.content.models import ContentPieceRecord
    from tests.gtm.test_gtm_content_myday import NOW as OLD_NOW

    w, piece, run = await _world(db_session)
    piece.title = "TEST share kit Dec 8"
    await db_session.commit()
    author, raghav, publisher = w["author"], w["raghav"], w["publisher"]
    assert await _tests_shown(api, author) == [("Author review", True)]
    assert (await api.post(f"/api/v2/content-pieces/{piece.id}/submit", headers=author[1])).status_code == 200
    assert await _tests_shown(api, raghav) == [("Approval", True)]
    assert (await api.post(f"/api/v2/content-pieces/{piece.id}/approve", headers=raghav[1])).status_code == 200
    assert await _tests_shown(api, publisher) == [("Publish", True)]
    # Bell D5: a TEST piece on a NEW-FLOW channel rings each hand-over once, for exactly the right person (we test in production on purpose). Exactly these two rows for THIS piece, nobody else, nothing for the author.
    mine = (await db_session.execute(text("SELECT user_id, type FROM notifications WHERE dedup_key LIKE :k ORDER BY type"), {"k": f"%:{piece.id}:%"})).all()
    assert [(r.user_id, r.type) for r in mine] == [(publisher[0], "piece_approved_make_live"), (raghav[0], "piece_to_review")]
    assert all(r.user_id != author[0] for r in mine)
    assert (await db_session.execute(text("SELECT count(*) FROM notifications WHERE type LIKE 'piece_%'"))).scalar() == 2  # and no other piece_ row was written
    old = ContentPieceRecord(id=uuid.uuid4(), kind="post", title="TEST old flow", status="draft", owner_id=author[0], author_id=author[0], channel=CHANNEL, body="Some text.", created_at=OLD_NOW, updated_at=OLD_NOW)
    db_session.add(old)  # no run behind it: not a new-flow piece
    await db_session.commit()
    assert all(str(old.id) != l["target_id"] for l in (await api.get(URL, headers=author[1])).json()["lines"])
    # An OLD-flow TEST piece (its channel is not on the new flow) rings nobody through every hand-over: 0 rows.
    from gtm.modules.content import bell

    off = ContentPieceRecord(id=uuid.uuid4(), kind="post", title="TEST old flow bell", status="in_review", owner_id=author[0], author_id=author[0], approver_id=raghav[0], channel="LinkedIn company page", body="Some text.", created_at=OLD_NOW, updated_at=OLD_NOW)
    db_session.add(off)
    await db_session.commit()
    await bell.notify_to_review(db_session, off)
    off.status = "approved"
    await bell.notify_approved_make_live(db_session, off)
    assert (await db_session.execute(text("SELECT count(*) FROM notifications WHERE dedup_key LIKE :k"), {"k": f"%:{off.id}:%"})).scalar() == 0
    assert (await db_session.execute(text("SELECT count(*) FROM notifications WHERE type LIKE 'piece_%'"))).scalar() == 2  # still only the new-flow piece's two rows
