"""Track G3: a new-flow run whose agent answer broke its contract (agent_state needs_attention) is ONE line for the piece's owner, 'Needs attention: <reason>', opening the new piece page. Read only."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import text

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from tests.gtm.test_gtm_content_myday import NOW, _person

URL = "/api/v2/content-myday/items"
OLD = "/api/v2/marketing/my-day?tz=UTC"
WHY = "Needs attention: the draft had no title (see X-11). Nothing was retried or spent. A Draft task was made for a person; Draft now tries again."
LINE = "Needs attention: the draft had no title. Open the piece to fix the brief or write it yourself."


async def _world(session, *, on=True, state="needs_attention", message=WHY):
    harika, h = await _person(session, "marketing", "Harika")
    vinay, v = await _person(session, "marketing", "Vinay")
    motion = MotionRecord(key="be-found", letter="A", name="Be found", sort_order=1)
    session.add(motion)
    await session.flush()
    session.add(ChannelRecord(motion_id=motion.id, name="Pillar pages", state="on_track", new_flow=on))
    piece = Piece(id=uuid.uuid4(), kind="post", title="Pillar draft", status="draft", owner_id=harika, author_id=harika, channel="Pillar pages", body="", created_at=NOW, updated_at=NOW)
    session.add(piece)
    seq = Sequence(id=uuid.uuid4(), name="Pillar", channel="Pillar pages", start_date=date(2026, 11, 1), status="approved", owner_id=harika)
    session.add(seq)
    await session.flush()
    step = Step(id=uuid.uuid4(), sequence_id=seq.id, position=0, kind="agent", agent="pipeline")
    session.add(step)
    run = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 16), piece_id=piece.id, agent_state=state, agent_message=message, theme="A theme")
    session.add(run)
    await session.flush()
    await session.execute(text(
        "INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, due_at, assigned_to_id, created_by_id, system_key, created_at, updated_at, workspace) "
        "VALUES (:id, 'marketing', :id, 'manual', 'Draft', 'open', 'medium', 'manual', :due, :o, :o, :k, :n, :n, 'marketing')"),
        {"id": uuid.uuid4(), "due": datetime(2026, 11, 18, 9, 0), "o": harika, "k": f"content_run:{run.id}:{step.id}", "n": NOW})
    await session.commit()
    return {"h": h, "v": v, "piece": piece, "run": run, "channel": await session.get(ChannelRecord, (await session.execute(text("SELECT id FROM mp_channel LIMIT 1"))).scalar())}


async def test_the_owner_gets_one_needs_attention_line_with_the_plain_reason_opening_the_new_piece_page(api, db_session):
    w = await _world(db_session)
    lines = (await api.get(URL, headers=w["h"])).json()["lines"]
    assert len(lines) == 1  # one line only: the normal Draft line is dropped
    line = lines[0]
    assert (line["step"], line["screen"], line["target_id"], line["kind"], line["channel"]) == ("Needs attention", "piece_new", str(w["piece"].id), "piece", "Pillar pages")
    assert line["sentence"] == LINE  # prefix not doubled, code (X-11) and the retry and Draft-task sentences left out
    for banned in ("Sequences", "Take action", "Draft now", "X-11", "Needs attention: Needs attention"):
        assert banned not in line["sentence"]


async def test_someone_else_the_flag_off_and_other_states_give_no_such_line(api, db_session):
    w = await _world(db_session)
    assert (await api.get(URL, headers=w["v"])).json() == {"lines": []}  # not the owner
    w["run"].agent_state = "failed"  # an old failure keeps today's line, not this one
    await db_session.commit()
    assert all(line["step"] != "Needs attention" for line in (await api.get(URL, headers=w["h"])).json()["lines"])
    w["run"].agent_state = "needs_attention"
    channel = await db_session.get(ChannelRecord, w["channel"].id)
    channel.new_flow = False
    await db_session.commit()
    assert (await api.get(URL, headers=w["h"])).json() == {"lines": []}  # flag off: nothing


async def test_a_message_without_the_prefix_or_with_nothing_still_reads_plainly_and_the_old_my_day_is_unchanged(api, db_session):
    w = await _world(db_session, message="the answer was cut off")
    assert (await api.get(URL, headers=w["h"])).json()["lines"][0]["sentence"] == "Needs attention: the answer was cut off. Open the piece to fix the brief or write it yourself."
    old_on = (await api.get(OLD, headers=w["h"])).json()
    w["run"].agent_message = None
    channel = await db_session.get(ChannelRecord, w["channel"].id)
    await db_session.commit()
    assert (await api.get(URL, headers=w["h"])).json()["lines"][0]["sentence"].startswith("Needs attention: the agent's answer could not be used.")
    channel.new_flow = False
    await db_session.commit()
    assert (await api.get(OLD, headers=w["h"])).json() == old_on  # the old My day says the same with the flag on or off


import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.usefixtures("old_flow_pieces_listed")  # the old My day list in these tests predates the new-flow-only rule (P1)
