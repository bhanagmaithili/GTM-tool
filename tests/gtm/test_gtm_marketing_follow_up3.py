"""Marketing follow-up 3: (42) a My day task title is never garbled by the code strip and is the SAME text in the row and the drawer; (30) every Review & send row for a piece of a sequence run gets its next step from
content_sequences/piece_next.py (the Sequences page's resolver), in the same words as the piece drawer, for every kind and every real data shape."""
from __future__ import annotations

import re
import uuid
from datetime import date

import pytest
from sqlalchemy import text

from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content_sequences import agent, next_action, piece_next, research_inputs
from gtm.modules.content_sequences.models import ContentStepRecord
from gtm.modules.myday import marketing_items as items
from gtm.modules.myday import marketing_words as words
from gtm.platform import workspace
from tests.gtm.test_gtm_content_review_fixes import _marketer
from tests.gtm.test_gtm_marketing_drawer_details import _with
from tests.gtm.test_gtm_marketing_follow_up import _row, _theme_waiting
from tests.gtm.test_gtm_marketing_follow_up2 import _drawer
from tests.gtm.test_gtm_marketing_my_day_fixes import NOW, URL, _person


DAY = date(2026, 11, 18)
T1 = "Approve C1 to C4 and K1, the C2 $500K illustration, and the C3 poll minimum votes"
T2, D2 = "Approve the UTM naming standard", "Standard and wording marked approved in C1 pack"
T3 = "Choose review-site order and the review-ask frequency (G2, Capterra, Gartner)"


@pytest.fixture(autouse=True)
def _marketing(db_session):
    workspace.scope(db_session, workspace.MARKETING)
    yield
    workspace.scope(db_session, workspace.SALES)


# 42: titles


def test_the_three_real_titles():
    assert words.plain_title(T1) == "Approve the listed items, the $500K illustration, and the poll minimum votes"  # no hole ("to and,")
    assert words.plain_title(T3) == T3 and "(G2, Capterra, Gartner)" in words.plain_title(T3)  # a real clause: G2 is a product
    assert words.purpose_of(T2, source=None, entity_type=None, description=None, done_when=D2) == "Done when: Standard and wording marked approved in the pack"  # 'in C1' became 'in the', not nothing
    assert not re.search(r"\bto and,|\bto\s*,", words.plain_title(T1))


@pytest.mark.parametrize("raw,shown", [
    ("Plan B1 6.1 review", "Plan review"), ("Record the B1 decisions", "Record the decisions"), ("Settle naming (D1 3.3)", "Settle naming"), ("Fix the X-11 launch page", "Fix the launch page"),
    ("Fix X-11 before launch", "Fix X-11 before launch"),  # the code is the thing acted on: the original stays
    ("R5.2", "R5.2"), ("Plan Q4 for B2B and H1 on G2", "Plan Q4 for B2B and H1 on G2"), ("Send the newsletter to the list", "Send the newsletter to the list"),
])
def test_titles_keep_known_words_and_never_break(raw, shown):
    assert words.plain_title(raw) == shown


def test_earlier_second_line_cases_still_pass():
    assert words.plain_text("Decisions on B1 6.1 items 1, 2 and 18 recorded") == "Decisions recorded"
    assert words.plain_text("recorded in D1 3.3") is None  # one word left: no second line


async def test_the_row_title_and_the_drawer_title_are_the_same_text(api, db_session):
    me, headers = await _person(db_session)
    for raw in (T1, T2, T3, "Plan B1 6.1 review", "Fix X-11 before launch", "Settle naming (D1 3.3)", "Plain task"):
        tid = await _with(db_session, me, "x")
        await db_session.execute(text("UPDATE tasks SET title=:t, description=NULL WHERE id=:i"), {"t": raw, "i": tid})
    rows = {i.source_id: i for i in await items.my_items(db_session, me, "UTC", NOW)}
    assert len(rows) == 7
    for tid, row in rows.items():
        assert (await api.get(f"{URL}/tasks/{tid}/details", headers=headers)).json()["title"] == row.title  # row_title == drawer_title
    assert any(r.title == words.plain_title(T1) for r in rows.values()) and any(r.title == T3 for r in rows.values())


# 30: the next step of an empty draft, one resolver


KINDS = ["newsletter", "post", "founder_post", "comparison_page", "page", "article", "case_study", "listing", "review_ask"]  # every piece kind a sequence can make (the ContentPiece kinds)
SHAPES = ["i_agent_waits_for_theme", "ii_open_theme_task_someone_else", "iii_theme_done_agent_not_started", "iv_linked_only_by_agent_piece_ids", "v_no_run_but_started_by_sequence", "vi_person_draft_task", "vii_agent_drafting", "viii_theme_set_agent_failed_draft_task_open"]


async def _shape(db_session, shape, kind, harika, raghav):
    args = {"i_agent_waits_for_theme": {"theme_task": False, "agent_state": "waiting"}, "ii_open_theme_task_someone_else": {"task_for": raghav}, "iii_theme_done_agent_not_started": {"theme_task": False},
            "iv_linked_only_by_agent_piece_ids": {"theme_task": False, "agent_state": "waiting"}, "v_no_run_but_started_by_sequence": {"theme_task": False}, "vi_person_draft_task": {"theme_task": False},
            "vii_agent_drafting": {"theme_task": False, "agent_state": "queued"}, "viii_theme_set_agent_failed_draft_task_open": {"theme_task": False}}[shape]
    piece, seq, run = await _theme_waiting(db_session, harika, raghav, kind=kind, title=f"{kind} seq", **args)
    if shape == "i_agent_waits_for_theme":
        run.agent_message = agent.WAIT_FOR_THEME
    if shape == "iv_linked_only_by_agent_piece_ids":
        run.agent_message, run.piece_id, run.agent_piece_ids = agent.WAIT_FOR_THEME, None, [str(piece.id)]
    if shape == "v_no_run_but_started_by_sequence":
        run.piece_id = None
        db_session.add(PieceEvent(piece_id=piece.id, kind="created", by_id=None, body=f"{piece_next.STARTED}{seq.name}", created_at=NOW))
    if shape == "viii_theme_set_agent_failed_draft_task_open":  # the live Newsletter / founder-post shape (Data, 20 Nov)
        run.theme, run.agent_state, run.agent_message = "A theme", "failed", "The agent couldn't draft this period (Studio finished but sent back no draft text). A Draft task was made for a person instead."
    if shape in ("vi_person_draft_task", "viii_theme_set_agent_failed_draft_task_open"):  # the agent could not draft: its step is a Draft task for a person
        step = (await db_session.execute(text("SELECT id FROM content_sequence_steps WHERE sequence_id=:s AND kind='agent'"), {"s": seq.id})).scalar_one()
        await db_session.execute(text("INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, system_key, assigned_to_id, workspace, due_at, created_at, updated_at) VALUES (:i, 'marketing', :i, 'manual', 'Draft', 'open', 'medium', 'content_sequence', :k, :u, 'marketing', :d, now(), now())"),
                                 {"i": uuid.uuid4(), "k": f"content_run:{run.id}:{step}", "u": harika, "d": __import__("datetime").datetime(2026, 11, 30, 5)})
    await db_session.flush()
    return piece, seq, run


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("kind", KINDS)
async def test_review_and_send_row_and_drawer_say_the_resolvers_words_for_every_kind_and_shape(api, db_session, kind, shape):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _shape(db_session, shape, kind, harika, raghav)
    out = await piece_next.resolved(db_session, piece, DAY, viewer_id=harika)
    row, drawer = await _row(api, hh, piece), await _drawer(api, hh, piece)
    assert out is not None  # every shape finds its sequence
    assert row["next_step"] == f"next step: {piece_next.empty_step(out, lambda i: {raghav: 'Raghav', harika: 'Harika'}.get(i, 'someone'), harika)}" and drawer["empty_note"] == piece_next.empty_note(out)
    assert "write the draft" not in row["next_step"] and "Write it here" not in drawer["empty_note"]  # a piece of a run never says it
    expect = {"i_agent_waits_for_theme": ("choose the theme", "Waiting for a theme"), "ii_open_theme_task_someone_else": ("Raghav chooses the theme", "Waiting for a theme"),
              "iii_theme_done_agent_not_started": ("the agent drafts it", "The agent is drafting it"), "iv_linked_only_by_agent_piece_ids": ("choose the theme", "Waiting for a theme"),
              "v_no_run_but_started_by_sequence": (f"part of the {seq.name} sequence", f"Part of the {seq.name} sequence"), "vi_person_draft_task": ("the agent couldn't draft this period", "The agent couldn't draft this period"),
              "vii_agent_drafting": ("the agent drafts it", "The agent is drafting it"), "viii_theme_set_agent_failed_draft_task_open": ("the agent returned no text. You write it, or press Draft now in Sequences (Edit, Periods)", "The agent returned no text")}[shape]
    if shape == "ii_open_theme_task_someone_else":
        assert row["next_step"].startswith("next step: ") and "choose" in row["next_step"] and "Waiting for a theme" in drawer["empty_note"]
    else:
        assert expect[0] in row["next_step"] and expect[1] in drawer["empty_note"]


async def test_a_comparison_waiting_for_research_is_one_line_with_no_do_it_in_review_and_send(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _theme_waiting(db_session, harika, raghav, kind="comparison_page", title="Beacon vs Rival", theme_task=False, agent_state="waiting")
    run.theme = "Beacon vs Rival"
    run.agent_message = await research_inputs.gap_message(db_session, run, piece, "comparison_page") or f"{next_action.RESEARCH_WAIT}. A comparison page needs the rival and real research about them. Do it on this period's piece in Review and send, then press Draft now."
    await db_session.flush()
    assert run.agent_message.startswith(next_action.RESEARCH_WAIT)
    row, drawer = await _row(api, hh, piece), await _drawer(api, hh, piece)
    assert row["next_step"] == "next step: add research notes about the rival, then press Draft now in Sequences (Edit, Periods)"
    assert drawer["empty_note"] == "No draft yet. Add research notes about the rival, then press Draft now in Sequences (Edit, Periods)."
    assert "Review and send" not in row["next_step"] + drawer["empty_note"] and "\n" not in row["next_step"]


async def test_a_piece_no_sequence_made_still_says_write_it(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    from tests.gtm.test_gtm_marketing_follow_up import _piece
    piece = _piece("Loose", "draft", harika, None, body="")
    db_session.add(piece)
    await db_session.flush()
    assert (await _row(api, hh, piece))["next_step"] == "next step: write the draft" and (await _drawer(api, hh, piece))["empty_note"] == "No draft yet. Write it here."


async def test_a_stale_open_theme_task_beside_a_theme_never_says_waiting_for_a_theme_and_the_producer_closes_it(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _theme_waiting(db_session, harika, raghav, kind="comparison_page", title="Beacon vs Rival", agent_state="waiting")  # (B): the Give-the-theme task is still open
    run.theme = "Beacon vs Rival"
    run.agent_message = f"{next_action.RESEARCH_WAIT}. A comparison page needs the rival. Do it on this period's piece in Review and send, then press Draft now."
    await db_session.flush()
    out = await piece_next.resolved(db_session, piece, DAY)
    assert out.kind == "agent" and not piece_next.waits_for_theme(out)
    assert (await _row(api, hh, piece))["next_step"] == "next step: add research notes about the rival, then press Draft now in Sequences (Edit, Periods)"
    assert (await _drawer(api, hh, piece))["empty_note"] == "No draft yet. Add research notes about the rival, then press Draft now in Sequences (Edit, Periods)."
    run.theme = ""  # no theme set: the theme IS what is missing
    await db_session.flush()
    assert piece_next.waits_for_theme(await piece_next.resolved(db_session, piece, DAY))


async def test_start_draft_closes_the_theme_task_once_the_theme_is_in(db_session, monkeypatch):
    harika, _ = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _theme_waiting(db_session, harika, raghav, kind="comparison_page", title="Beacon vs Rival", agent_state="waiting")
    run.theme = "Beacon vs Rival"
    await db_session.flush()
    steps = [st for st in (await db_session.execute(text("SELECT id FROM content_sequence_steps WHERE sequence_id=:s"), {"s": seq.id})).all()]
    assert steps
    from sqlalchemy import select
    from gtm.modules.content_sequences.models import ContentStepRecord as Step
    from gtm.platform.types import utc_now_naive
    rows = list((await db_session.scalars(select(Step).where(Step.sequence_id == seq.id).order_by(Step.position))).all())
    async def _ready(*_a, **_k):
        return None

    monkeypatch.setattr(agent, "unavailable", _ready)
    await agent.start_draft(db_session, seq, run, rows, utc_now_naive())  # it may then wait for research or a brief; the theme task is closed once the theme is in
    left = (await db_session.execute(text("SELECT status FROM tasks WHERE system_key LIKE :k"), {"k": f"content_run:{run.id}:%"})).scalars().all()
    assert left and "open" not in left  # never left open beside a theme the run already has


async def test_package_failed_says_press_package_again(db_session):
    harika, _ = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _theme_waiting(db_session, harika, raghav, kind="comparison_page", title="Beacon vs Rival", body="Text", theme_task=True)
    piece.status, run.theme, run.agent_state = "approved", "A theme", "package_failed"
    db_session.add(ContentStepRecord(sequence_id=seq.id, position=3, kind="publish", user_id=harika))
    await db_session.flush()
    out = await piece_next.resolved(db_session, piece, DAY)
    assert out.sentence.startswith("Packaging failed: press Package again.")
