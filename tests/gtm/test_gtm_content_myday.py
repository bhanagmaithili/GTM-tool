"""Phase 1 track G (M-2.12): GET /content-myday/items. Only the triggered current step, only on the person it is on, only for channels with the new flow ON; nothing created, nothing sent; the old screens say the same."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import text

from gtm.modules.content import bell
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

URL = "/api/v2/content-myday/items"
OLD = "/api/v2/marketing/my-day?tz=UTC"
MARKETING = {workspace.HEADER: "marketing"}
NOW = datetime(2026, 11, 17, 12, 0)


async def _person(session, role, name):
    user = await make_user(session, role=role, name=name)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _channels(session, *, blog=True, pillar=False):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", sort_order=1)
    session.add(motion)
    await session.flush()
    blog_row = ChannelRecord(motion_id=motion.id, name="Blog articles (5)", state="on_track", new_flow=blog)
    pillar_row = ChannelRecord(motion_id=motion.id, name="Pillar pages", state="on_track", new_flow=pillar)
    session.add_all([blog_row, pillar_row])
    await session.flush()
    return blog_row, pillar_row


async def _piece(session, title, status, *, owner, approver=None, channel="Blog articles", body="Some text."):
    piece = Piece(id=uuid.uuid4(), kind="post", title=title, status=status, owner_id=owner, author_id=owner, approver_id=approver, channel=channel, body=body, created_at=NOW, updated_at=NOW)
    session.add(piece)
    await session.flush()
    return piece


async def _world(session):
    harika, h = await _person(session, "marketing", "Harika")
    vinay, v = await _person(session, "marketing", "Vinay")
    raghav, r = await _person(session, "marketing_head", "Raghav")
    blog, pillar = await _channels(session)
    drafting = await _piece(session, "Draft with Harika", "draft", owner=harika)
    empty = await _piece(session, "Empty draft Harika", "draft", owner=harika, body="")
    review = await _piece(session, "In review with Vinay", "in_review", owner=harika, approver=vinay)
    live = await _piece(session, "Approved for Raghav", "approved", owner=raghav)
    await _piece(session, "Pillar draft", "draft", owner=harika, channel="Pillar pages")  # a channel with the flag OFF
    await _piece(session, "[TEST] a test piece", "draft", owner=harika)
    await _piece(session, "A loose piece", "draft", owner=harika, channel=None)
    await session.commit()
    return {"h": (harika, h), "v": (vinay, v), "r": (raghav, r), "blog": blog, "pillar": pillar, "drafting": drafting, "empty": empty, "review": review, "live": live}


def _titles(body):
    return {line["title"]: line for line in body["lines"]}


async def test_each_person_sees_only_the_step_that_is_on_them_with_its_channel_step_name_and_screen(api, db_session):
    w = await _world(db_session)
    harika = _titles((await api.get(URL, headers=w["h"][1])).json())
    assert set(harika) == {"Draft with Harika", "Empty draft Harika"}  # not the piece in review (Vinay's), not the approved one (Raghav's), not the other channel, not tests, not loose pieces
    assert harika["Draft with Harika"]["step"] == "Author review" and harika["Empty draft Harika"]["step"] == "Draft"
    assert all(line["channel"] == "Blog articles (5)" and line["channel_id"] == str(w["blog"].id) and line["screen"] == "piece" and line["kind"] == "piece" for line in harika.values())
    assert harika["Draft with Harika"]["target_id"] == str(w["drafting"].id) and harika["Draft with Harika"]["key"] == f"piece:{w['drafting'].id}"
    vinay = _titles((await api.get(URL, headers=w["v"][1])).json())
    assert set(vinay) == {"In review with Vinay"} and vinay["In review with Vinay"]["step"] == "Approval" and vinay["In review with Vinay"]["target_id"] == str(w["review"].id)
    raghav = _titles((await api.get(URL, headers=w["r"][1])).json())
    assert set(raghav) == {"Approved for Raghav"} and raghav["Approved for Raghav"]["step"] == "Publish"


async def test_a_step_on_someone_else_is_not_shown_and_moves_with_the_hand_over(api, db_session):
    w = await _world(db_session)
    assert "In review with Vinay" not in _titles((await api.get(URL, headers=w["h"][1])).json())
    w["review"].status, w["review"].owner_id = "sent_back", w["h"][0]  # sent back: the step is Harika's again, Vinay's is gone
    await db_session.commit()
    assert "In review with Vinay" in _titles((await api.get(URL, headers=w["h"][1])).json())
    assert (await api.get(URL, headers=w["v"][1])).json() == {"lines": []}


async def test_flag_off_returns_nothing_and_on_returns_the_lines(api, db_session):
    w = await _world(db_session)
    assert len((await api.get(URL, headers=w["h"][1])).json()["lines"]) == 2
    w["blog"].new_flow = False
    await db_session.commit()
    for who in ("h", "v", "r"):
        assert (await api.get(URL, headers=w[who][1])).json() == {"lines": []}
    w["pillar"].new_flow = True  # only the Pillar channel on now
    await db_session.commit()
    assert set(_titles((await api.get(URL, headers=w["h"][1])).json())) == {"Pillar draft"}


async def test_only_marketing_people_get_a_page_others_get_403_and_a_marketing_person_with_nothing_gets_empty(api, db_session):
    w = await _world(db_session)
    ae = {**bearer(token_for(await make_user(db_session, role="ae"), "ae")), **MARKETING}
    sdr = {**bearer(token_for(await make_user(db_session, role="sdr"), "sdr")), **MARKETING}
    partner_user, partner = await _person(db_session, "marketing", "In Partnerships")
    partner = {**partner, workspace.HEADER: "partner"}
    assert (await api.get(URL)).status_code in (401, 403)
    for who in (ae, sdr, partner):
        assert (await api.get(URL, headers=who)).status_code == 403
    _, idle = await _person(db_session, "marketing", "Nobody Yet")
    assert (await api.get(URL, headers=idle)).json() == {"lines": []}
    assert w


async def test_view_as_shows_the_person_viewed_and_changes_nothing(api, db_session):
    w = await _world(db_session)
    admin = await make_user(db_session, role="admin")
    viewing = {**bearer(token_for(w["v"][0], "marketing", impersonated_by=admin)), **MARKETING}
    assert set(_titles((await api.get(URL, headers=viewing)).json())) == {"In review with Vinay"}


async def test_the_read_creates_no_task_and_no_bell_and_the_hand_over_bell_comes_once(api, db_session):
    w = await _world(db_session)
    before = {t: (await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar() for t in ("tasks", "notifications", "content_pieces")}
    for _ in range(2):
        await api.get(URL, headers=w["v"][1])
        await api.get(URL, headers=w["h"][1])
    assert {t: (await db_session.execute(text(f"SELECT count(*) FROM {t}"))).scalar() for t in before} == before
    # the one bell is the existing hand-over bell: asking twice is one open alert for the next person
    await bell.notify_to_review(db_session, w["review"])
    await bell.notify_to_review(db_session, w["review"])
    await db_session.commit()
    rows = (await db_session.execute(text("SELECT user_id, type FROM notifications WHERE dismissed_at IS NULL"))).all()
    assert [(r.user_id, r.type) for r in rows] == [(w["v"][0], "piece_to_review")]


async def test_the_old_my_day_says_the_same_with_the_flag_on_or_off(api, db_session):
    w = await _world(db_session)
    on = [(await api.get(OLD, headers=w[k][1])).json() for k in ("h", "v", "r")]
    await api.get(URL, headers=w["h"][1])
    w["blog"].new_flow = False
    await db_session.commit()
    assert [(await api.get(OLD, headers=w[k][1])).json() for k in ("h", "v", "r")] == on


async def test_lines_are_listed_by_due_date_then_title(api, db_session):
    w = await _world(db_session)
    lines = (await api.get(URL, headers=w["h"][1])).json()["lines"]
    keys = [(line["due_on"] is None, line["due_on"] or "", line["title"].lower()) for line in lines]
    assert keys == sorted(keys)


async def test_an_empty_draft_the_agent_is_writing_is_nobodys_step_until_the_draft_lands(api, db_session):
    from datetime import date

    from gtm.modules.content_sequences.models import ContentRunRecord as Run
    from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
    from gtm.modules.content_sequences.models import ContentStepRecord as Step

    w = await _world(db_session)
    harika = w["h"][0]
    piece = await _piece(db_session, "Agent is writing", "draft", owner=harika, body="")
    seq = Sequence(id=uuid.uuid4(), name="Weekly post", start_date=date(2026, 11, 1), status="approved", owner_id=harika)
    db_session.add(seq)
    await db_session.flush()
    db_session.add(Step(id=uuid.uuid4(), sequence_id=seq.id, position=0, kind="agent", agent="agent-1"))
    run = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 16), piece_id=piece.id, agent_state="queued", theme="A theme")
    db_session.add(run)
    await db_session.commit()
    assert "Agent is writing" not in _titles((await api.get(URL, headers=w["h"][1])).json())
    run.agent_state, piece.body = "drafted", "The agent's text."
    await db_session.commit()
    assert "Agent is writing" in _titles((await api.get(URL, headers=w["h"][1])).json())


import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.usefixtures("old_flow_pieces_listed")  # the old My day list in these tests predates the new-flow-only rule (P1)
