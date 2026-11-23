"""Marketing follow-up 2: ONE resolver for the next step (Review & send row, My day reason, piece drawer all read content_sequences/piece_next.py, which is the Sequences page's next_action),
and no spec codes or server-log words on a task line."""
from __future__ import annotations

import re
import uuid
from datetime import date

import pytest
from sqlalchemy import text

from gtm.modules.content_sequences import agent, next_action, piece_next
from gtm.modules.content_sequences.models import ContentStepRecord
from gtm.modules.myday import marketing_items as items
from gtm.modules.myday import marketing_words as words
from gtm.platform import workspace
from tests.gtm.test_gtm_content_review_fixes import PIECES, _marketer
from tests.gtm.test_gtm_content_sequence_theme_block import BASE
from tests.gtm.test_gtm_marketing_follow_up import _piece, _row, _theme_waiting
from tests.gtm.test_gtm_marketing_my_day_fixes import NOW, _person

DAY = date(2026, 11, 18)


@pytest.fixture(autouse=True)
def _marketing(db_session):
    workspace.scope(db_session, workspace.MARKETING)
    yield
    workspace.scope(db_session, workspace.SALES)


async def _page(api, headers, seq):
    return next(r for r in (await api.get(f"{BASE}/rows", headers=headers)).json()["rows"] if r["id"] == str(seq.id))


async def _drawer(api, headers, piece):
    return (await api.get(f"{PIECES}/{piece.id}", headers=headers)).json()


CASES = [  # name, builder arguments, the row's words for Harika, the drawer's note
    ("theme task open", {}, "next step: choose the theme", "No draft yet. Waiting for a theme."),
    ("no theme task, agent waits for the theme (the case Sanity saw)", {"theme_task": False, "agent_state": "waiting", "message": agent.WAIT_FOR_THEME}, "next step: choose the theme", "No draft yet. Waiting for a theme."),
    ("agent drafting", {"theme_task": False, "agent_state": "queued"}, "next step: the agent drafts it", "No draft yet. The agent is drafting it."),
]


@pytest.mark.parametrize("name,args,row_text,note", CASES, ids=[c[0] for c in CASES])
async def test_three_screens_agree_for_an_empty_draft(api, db_session, name, args, row_text, note):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, rh = await _marketer(db_session, "marketing_head", "Raghav")
    args = dict(args)
    message = args.pop("message", None)
    piece, seq, run = await _theme_waiting(db_session, harika, raghav, kind="newsletter", title="Newsletter", **args)
    if message:
        run.agent_message = message
    await db_session.flush()
    out = await piece_next.resolved(db_session, piece, DAY)
    row, drawer, page = await _row(api, hh, piece), await _drawer(api, hh, piece), await _page(api, hh, seq)
    assert row["next_step"] == row_text and drawer["empty_note"] == note  # Review & send and the drawer
    assert row["next_step"] == f"next step: {piece_next.empty_step(out, lambda i: 'x', harika)}" and drawer["empty_note"] == piece_next.empty_note(out)  # both ARE the resolver's words
    if "theme" in row_text:
        assert piece_next.waits_for_theme(out) and page["sentence"].startswith(next_action.THEME_WAIT)  # Sequences says it too
        assert (await _row(api, rh, piece))["next_step"] == "next step: Harika chooses the theme" or out.who == raghav
        mine = {i.title: i for i in await items.my_items(db_session, harika, "UTC", NOW)}  # My day
        assert [i for t, i in mine.items() if i.source_id == str(piece.id) and "Waiting for a theme" in (i.reason or "")] or any(i.open_as == "task" and "theme" in i.title.lower() for i in mine.values())
    else:
        assert not piece_next.waits_for_theme(out) and page["sentence"].startswith("The agent is drafting")


async def test_a_draft_with_no_run_says_write_it_everywhere(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    piece = _piece("Loose draft", "draft", harika, None, body="")
    db_session.add(piece)
    await db_session.flush()
    assert (await _row(api, hh, piece))["next_step"] == "next step: write the draft" and (await _drawer(api, hh, piece))["empty_note"] == "No draft yet. Write it here."  # no theme claim without a run


@pytest.mark.parametrize("status,viewer,row_has,page_has", [("draft", "raghav", "send it for review", "Harika"), ("in_review", "raghav", "waiting on you", "Raghav to approve"),
                                                            ("sent_back", "raghav", "Harika changes it", "Sent back. Harika fixes it"), ("approved", "raghav", "you make it live", "Raghav makes it live")])
async def test_row_and_sequences_name_the_same_person_and_step_for_a_piece_with_text(api, db_session, status, viewer, row_has, page_has):
    harika, _ = await _marketer(db_session, name="Harika")
    raghav, rh = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _theme_waiting(db_session, harika, raghav, kind="newsletter", title="Newsletter", body="Some text", theme_task=False)
    piece.status = status
    piece.owner_id = raghav if status == "in_review" else harika
    run.theme, run.agent_state = "A theme", "drafted"
    db_session.add_all([ContentStepRecord(sequence_id=seq.id, position=3, kind="review", user_id=raghav), ContentStepRecord(sequence_id=seq.id, position=4, kind="publish", user_id=raghav)])
    await db_session.flush()
    out = await piece_next.resolved(db_session, piece, DAY)
    page = await _page(api, rh, seq)
    assert row_has in (await _row(api, rh, piece))["next_step"] and out is not None and page_has in page["sentence"]
    assert (await _drawer(api, rh, piece))["empty_note"] is None  # a piece with text has no empty note


def test_the_wait_words_are_one_constant():
    assert agent.WAIT_FOR_THEME.startswith(next_action.THEME_WAIT)


# 39: task lines


CODE = re.compile(r"\b[A-Z]{1,3}\d+(?:[.-]\d+)*\b|§|\bitems? \d+|\b\d+\.\d+\b")


@pytest.mark.parametrize("raw,clean", [
    ("Decisions on B1 6.1 items 1, 2 and 18 recorded", "Decisions recorded"),
    ("Decisions recorded in D1 3.3", "Decisions recorded"),
    ("Done on D1 7.2 item 3", None),
    ("R5.2", None),
    ("X-11 E47-1 A2-3", None),
    ("The plan of record (§ 4) is signed off", "The plan of record is signed off"),
    ("Send the newsletter to the list", "Send the newsletter to the list"),
])
def test_plain_text_strips_spec_codes(raw, clean):
    assert words.plain_text(raw) == clean


def test_a_done_when_line_with_only_codes_has_no_second_line_and_the_real_examples_read_plainly():
    assert words.purpose_of("Record decisions", source=None, entity_type=None, description=None, done_when="Decisions on B1 6.1 items 1, 2 and 18 recorded") == "Done when: Decisions recorded"
    assert words.purpose_of("Record decisions", source=None, entity_type=None, description=None, done_when="recorded in D1 3.3") is None  # 1 word left
    assert words.purpose_of("Record decisions", source=None, entity_type=None, description="The sync hit an unexpected error. It is in the server log.", done_when=None) == "The sync stopped with an error. Ask an admin to check Settings > Integrations."
    title, reason = words.task_words("task", "Plan B1 6.1 review", None, days_late=0, since=None, event=None)
    assert title == "Plan review" and CODE.search(title) is None and reason is None


async def _line(session, owner, title, *, done_when=None, description=None, source="manual", key=None):
    await session.execute(text(
        "INSERT INTO tasks (id, entity_type, entity_id, task_type, title, description, done_when, status, priority, source, system_key, due_at, assigned_to_id, created_by_id, created_at, updated_at, workspace) "
        "VALUES (:id, 'marketing', :id, 'manual', :t, :d, :w, 'open', 'medium', :src, :k, :due, :o, :o, :n, :n, 'marketing')"),
        {"id": uuid.uuid4(), "t": title, "d": description, "w": done_when, "src": source, "k": key, "due": NOW, "o": owner, "n": NOW})


async def test_no_my_day_task_line_carries_a_spec_code(db_session):
    person, _ = await _person(db_session, name="Harika")
    for title, done in [("Record the B1 decisions", "Decisions on B1 6.1 items 1, 2 and 18 recorded"), ("Settle naming (D1 3.3)", "recorded in D1 3.3"), ("Fix the X-11 launch page", "E47-1 and A2-3 closed, then the page is live"), ("Plain task", None)]:
        await _line(db_session, person, title, done_when=done)
    rows = await items.my_items(db_session, person, "UTC", NOW)
    assert len(rows) == 4 and not [i for i in rows if CODE.search(i.title) or CODE.search(i.reason or "")]
    assert next(i for i in rows if i.title == "Record the decisions").reason == "Done when: Decisions recorded"


async def test_a_failed_google_sync_task_with_the_old_raw_text_reads_as_an_action(db_session):
    person, _ = await _person(db_session, name="Harika")
    await _line(db_session, person, "Google sync failed for the week of 16 Nov 2026", description="The sync hit an unexpected error. It is in the server log.", source="google_sync", key="google_sync_failed")
    row = next(i for i in await items.my_items(db_session, person, "UTC", NOW) if "Google sync" in i.title)
    assert "server log" not in (row.reason or "") and "unexpected error" not in (row.reason or "")
    assert row.title == "Fix the Google sync" and row.reason.startswith("It failed for") and row.link == words.SYNC_SETTINGS


import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.usefixtures("old_flow_pieces_listed")  # these tests predate the new-flow-only My day (P1)
