"""Marketing follow-up after train 496: My drafts holds only drafts (29), one next-step rule shared with the Sequences page (30), a real purpose line on tasks (31), one Checker wording and count (32),
the viewer's named zone and IST fallback (33), and the producer paths of the four bell kinds, the accepted-fail reason and the make-live measure rules through the real endpoints."""
from __future__ import annotations

import pathlib
import uuid
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.content import checker_words, queues
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import checker, measure_tasks, piece_next
from gtm.modules.content_sequences.models import ContentRunRecord, ContentSequenceRecord, ContentStepRecord
from gtm.modules.myday import marketing as my_day_api
from gtm.modules.myday import marketing_items as items
from gtm.modules.myday import marketing_words as words
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_review_fixes import PIECES, _make, _marketer, _newsletter
from tests.gtm.test_gtm_content_sequence_theme_block import BASE, _waiting
from tests.gtm.test_gtm_marketing_fix_acceptance import NOT_MARKETING, _pillar_pair
from tests.gtm.test_gtm_marketing_my_day_fixes import NOW, _person, _task

ROOT = pathlib.Path(__file__).resolve().parents[2]
DAY = "/api/v2/marketing/my-day"
SCOPES = {"mine": "waiting_on_me", "approving": "approving", "ready": "ready_to_make_live", "authored": "my_drafts", "all": "all"}


@pytest.fixture(autouse=True)
def _marketing(db_session):
    workspace.scope(db_session, workspace.MARKETING)
    yield
    workspace.scope(db_session, workspace.SALES)


def _piece(title, status, author, approver=None, body="Some text", kind="post"):
    return Piece(id=uuid.uuid4(), kind=kind, title=title, body=body, status=status, author_id=author, owner_id=author, approver_id=approver, created_at=NOW, updated_at=NOW)


# 29: My drafts


async def test_my_drafts_holds_only_pieces_still_being_written_and_counts_equal_rows(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, rh = await _marketer(db_session, "marketing_head", "Raghav")
    for title, status in (("Draft one", "draft"), ("Sent back one", "sent_back"), ("In review one", "in_review"), ("Approved one", "approved"), ("Approved two", "approved"), ("Posted one", "posted"), ("[TEST] draft", "draft")):
        db_session.add(_piece(title, status, harika, raghav))
    db_session.add(_piece("Someone else's draft", "draft", raghav, harika))
    await db_session.flush()
    for who, headers in ((harika, hh), (raghav, rh)):
        counts = (await api.get(f"{PIECES}/counts", headers=headers)).json()
        for scope, key in SCOPES.items():
            assert counts[key] == len(await _titles(api, headers, scope)), (who, scope)
    assert await _titles(api, hh, "authored") == {"Draft one", "Sent back one"}  # not the approved ones (they are Ready to make live or All), not in review, not posted, not a test
    assert (await api.get(f"{PIECES}/counts", headers=hh)).json()["my_drafts"] == 2
    assert {"Approved one", "Approved two"} <= await _titles(api, hh, "all") and await _titles(api, hh, "ready") == {"Approved one", "Approved two"}  # Harika has no make-live step, so she makes her own pieces live
    assert {p.title for p in await queues.my_drafts(db_session, raghav)} == {"Someone else's draft"}


async def _titles(api, headers, scope):
    return {r["title"] for r in (await api.get(PIECES, headers=headers, params={"scope": scope})).json()}


# 30: one next-step rule


async def _theme_waiting(db_session, author, approver, *, kind="post", title="Founder post", body="", agent=True, theme_task=True, agent_state=None, task_title="Give the theme", task_for=None):
    piece = _piece(title, "draft", author, approver, body=body, kind=kind)
    seq = ContentSequenceRecord(name=title, channel="LinkedIn founder posts", piece_kind=kind, status="approved", interval_days=14, start_date=date(2026, 11, 16), owner_id=author)
    db_session.add_all([piece, seq])
    await db_session.flush()
    theme = ContentStepRecord(sequence_id=seq.id, position=1, kind="theme_request", user_id=author, label="Give the theme")
    steps = [theme] + ([ContentStepRecord(sequence_id=seq.id, position=2, kind="agent", agent="pipeline")] if agent else [])
    run = ContentRunRecord(sequence_id=seq.id, period_start=date(2026, 11, 16), piece_id=piece.id, agent_state=agent_state)
    db_session.add_all([*steps, run])
    await db_session.flush()
    if theme_task:
        await db_session.execute(text("INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, system_key, assigned_to_id, workspace, due_at, created_at, updated_at) VALUES (:i, 'marketing', :i, 'manual', :t, 'open', 'medium', 'content_sequence', :k, :u, 'marketing', :d, now(), now())"),
                                 {"i": uuid.uuid4(), "t": task_title, "k": f"content_run:{run.id}:{theme.id}", "u": task_for or author, "d": datetime(2026, 11, 18, 5)})
    return piece, seq, run


async def _row(api, headers, piece, scope="all"):
    return next(r for r in (await api.get(PIECES, headers=headers, params={"scope": scope})).json() if r["id"] == str(piece.id))


@pytest.mark.parametrize("kind,title", [("newsletter", "November newsletter"), ("post", "Founder post"), ("comparison_page", "Beacon vs Rival")])
async def test_an_empty_piece_waiting_for_its_theme_says_choose_the_theme_the_way_the_sequences_page_does(api, db_session, kind, title):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, rh = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, _ = await _theme_waiting(db_session, harika, raghav, kind=kind, title=title)
    assert (await _row(api, hh, piece))["next_step"] == "next step: choose the theme"  # not "write the draft"
    assert (await _row(api, rh, piece))["next_step"] == "next step: Harika chooses the theme"  # someone else looking: names who
    page = next(r for r in (await api.get(f"{BASE}/rows", headers=hh)).json()["rows"] if r["id"] == str(seq.id))
    res = await piece_next.resolved(db_session, piece, date(2026, 11, 18))
    assert res is not None and res.kind == "theme_request" and res.label == page["step_label"] == "Give the theme"  # the same step, the same words
    assert page["sentence"].split(".")[0] == res.sentence.split(".")[0]  # Sequences says the same first sentence


async def test_the_other_next_steps_keep_their_words(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, rh = await _marketer(db_session, "marketing_head", "Raghav")
    plain = _piece("No run", "draft", harika, raghav, body="")
    written = _piece("Written", "draft", harika, raghav)
    unassigned = _piece("Written, nobody to approve", "draft", harika, None)
    review = _piece("In review", "in_review", harika, raghav)
    back = _piece("Sent back", "sent_back", harika, raghav)
    drafting, _, _ = await _theme_waiting(db_session, harika, raghav, title="Agent is drafting", theme_task=False, agent_state="queued")
    db_session.add_all([plain, written, unassigned, review, back])
    await db_session.flush()
    said = {p.title: (await _row(api, hh, p))["next_step"] for p in (plain, written, unassigned, review, back, drafting)}
    assert said == {"No run": "next step: write the draft", "Written": "next step: send it for review", "Written, nobody to approve": "next step: pick who approves it",
                    "In review": "waiting on Raghav: approval", "Sent back": "next step: you change it and send it for review", "Agent is drafting": "next step: the agent drafts it"}
    assert (await _row(api, rh, review))["next_step"] == "waiting on you: approval"


async def test_my_day_says_choose_the_theme_once_for_a_theme_waiting_piece(db_session):
    harika, _ = await _person(db_session, name="Harika")
    raghav, _ = await _person(db_session, "marketing_head", "Raghav")
    piece, _, _ = await _theme_waiting(db_session, harika, raghav, task_for=raghav)  # the theme task is on someone else's list: the piece row says it
    rows = {i.title: i for i in await items.my_items(db_session, harika, "UTC", NOW)}
    assert "Choose the theme: Founder post" in rows and not any(t.startswith("Finish the draft") for t in rows)
    assert rows["Choose the theme: Founder post"].reason.startswith("Post · Waiting for a theme")
    with_task, _, _ = await _theme_waiting(db_session, harika, raghav, title="Newsletter", kind="newsletter", task_title="Give the theme for Newsletter (2026-11-16)")  # its theme task is on the list: ONE row for it, not two
    again = await items.my_items(db_session, harika, "UTC", NOW)
    assert [i.title for i in again if "Newsletter" in i.title] == ["Choose the theme: Newsletter"] and next(i for i in again if "Newsletter" in i.title).open_as == "task"
    assert with_task.id is not None and words.piece_words(piece, harika, approver_name=None, check_rows=[], theme_waiting=False)[0] == "Finish the draft: Founder post"  # a piece with no theme question keeps its words


# 31: a real purpose line


def test_a_task_row_never_gives_its_creator_or_its_date_as_the_reason():
    for what in ("task", "decision", "theme", "step", "measure"):
        _, reason = words.task_words(what, "Plain thing", None, days_late=0, since=NOW, event=None, creator="Rakesh")
        assert "Added by" not in (reason or "") and "Rakesh" not in (reason or "")  # the creator is never a reason (a "Waiting since" day on a decision is a different thing)
    assert "17 Nov" not in (words.task_words("task", "Plain thing", None, days_late=0, since=NOW, event=None, creator="Rakesh")[1] or "")
    assert words.task_words("task", "Plain thing", None, days_late=0, since=NOW, event=None, creator="Rakesh") == ("Plain thing", None)  # nothing to say: no second line


@pytest.mark.parametrize("fields,reason", [
    ({"source": "expansion"}, "A customer reached a moment worth growing. Accepting or declining the play decides whether Marketing starts it."),
    ({"source": "community"}, "A community thread waits for a reply. Answering it, or closing the card, finishes this."),
    ({"entity_type": "company", "title": "Draft the account page: Acme"}, "Part of setting up this Tier 1 account. The account is not fully set up until it is done."),
    ({"done_when": "The page is live on the site\nsecond line"}, "Done when: The page is live on the site"),
    ({"description": "Collect three customer quotes for the November case study."}, "Collect three customer quotes for the November case study."),
    ({"description": "fyi"}, None),  # too short to mean anything
    ({"description": "Plain thing"}, None),  # only repeats the title
    ({"description": "  \n "}, None),
    ({}, None),
])
def test_the_purpose_comes_from_what_the_task_carries_and_is_left_out_when_it_carries_nothing(fields, reason):
    title = fields.pop("title", "Plain thing")
    assert words.task_words("task", title, None, days_late=0, since=NOW, event=None, **fields)[1] == reason


async def test_my_day_task_rows_carry_the_purpose_or_no_second_line(db_session):
    me, _ = await _person(db_session)
    briefed = await _task(db_session, me, "Brief the agency", NOW + timedelta(days=1))
    await db_session.execute(text("UPDATE tasks SET description='Send the November brief and the brand pack to the agency.' WHERE id=:i"), {"i": briefed})
    await _task(db_session, me, "Plain thing", NOW + timedelta(days=1))
    await _task(db_session, me, "Reply in the thread", NOW + timedelta(days=1), source="community")
    out = {i.title: i for i in await items.my_items(db_session, me, "UTC", NOW)}
    assert out["Brief the agency"].reason == "Send the November brief and the brand pack to the agency."
    assert out["Plain thing"].reason is None
    assert out["Reply in the thread"].reason.startswith("A community thread waits for a reply.")
    assert all("Added by" not in (i.reason or "") for i in out.values())


# 32: one Checker wording and count


ROWS = [{"result": "fail"}, {"result": "fail"}, {"result": "fail"}] + [{"result": "pass"}] * 8


@pytest.mark.parametrize("verdict,rows,line", [
    ("fail", ROWS, "Checker: 3 of 11 checks failed"), ("flag", [{"result": "warn"}] + [{"result": "pass"}] * 10, "Checker: 1 of 11 checks flagged"),
    ("pass", [{"result": "pass"}] * 11, "Checker: all 11 passed"), ("pass", [], "Checker: passed"), ("fail", [], "Checker: failed"), (None, [], "Checker: not run yet"), (None, ROWS, "Checker: not run yet"),
])
def test_one_checker_line_for_every_verdict(verdict, rows, line):
    assert checker_words.line(verdict, rows) == line


def test_my_day_and_the_history_line_use_that_one_line_and_the_old_words_are_gone():
    assert words.checker_part("fail", ROWS) == checker_words.line("fail", ROWS) == "Checker: 3 of 11 checks failed"
    assert words.checker_part("pass", ROWS) is None and words.checker_part(None, []) is None  # nothing to look at: no Checker part in a reason
    answer = {"check": {"verdict": "fail", "checks": [{"id": f"C{i}", "result": r["result"], "flags": [{"issue": "x"}] * 2} for i, r in enumerate(ROWS)]}}
    assert checker.short_line(answer) == "Checker: 3 of 11 checks failed"  # the count is checks, not the 6 flags inside them
    assert checker.short_line({"check": "all good"}) == checker_words.NOT_RUN == "Checker: not run yet"
    for path in [*(ROOT / "gtm").rglob("*.py"), *(ROOT / "frontend" / "src" / "features" / "marketing").rglob("*.ts*")]:
        if not path.name.endswith((".test.ts", ".test.tsx")):
            assert "answered without a pass" not in path.read_text(), path  # the old empty-Checker sentence lives nowhere


async def test_my_day_reason_and_the_piece_row_say_the_same_checker_line(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, rh = await _marketer(db_session, "marketing_head", "Raghav")
    piece = _piece("Pillar", "in_review", harika, raghav)
    piece.check_verdict, piece.check_raw = "fail", {"checks": [{"id": f"C{i}", "result": r["result"]} for i, r in enumerate(ROWS)]}
    db_session.add(piece)
    await db_session.flush()
    mine = next(i for i in await items.my_items(db_session, raghav, "UTC", NOW) if i.source_id == str(piece.id))
    assert "Checker: 3 of 11 checks failed" in mine.reason
    detail = (await api.get(f"{PIECES}/{piece.id}", headers=rh)).json()
    assert checker_words.line(detail["check_verdict"], detail["check_rows"]) == "Checker: 3 of 11 checks failed"  # the drawer's rows give the same count


# 33: the viewer's zone, named; IST when none


async def test_my_day_follows_the_work_zone_then_ist_never_utc(api, db_session, monkeypatch):
    asked = []
    real = my_day_api.local_day
    monkeypatch.setattr(my_day_api, "local_day", lambda tz, *a, **k: (asked.append(tz), real(tz, *a, **k))[1])
    ist, ih = await _person(db_session, name="Rakesh")
    pst, ph = await _person(db_session, name="Zoe")
    await db_session.execute(text("UPDATE users SET work_timezone='America/Los_Angeles' WHERE id=:i"), {"i": pst})
    await api.get(DAY, headers=ih)
    await api.get(DAY, headers=ph)
    await api.get(f"{DAY}?tz=Europe/London", headers=ih)  # an explicit zone from the browser wins
    assert asked == ["Asia/Kolkata", "America/Los_Angeles", "Europe/London"]


# the bell: the four kinds through their producers, in the inbox API with their links, and never for Sales or Partners


async def test_the_four_bell_kinds_are_made_by_their_producers_and_the_inbox_shows_them_with_their_links(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    vinay, vh = await _marketer(db_session, name="Vinay")
    raghav, rh = await _marketer(db_session, "marketing_head", "Raghav")
    outsiders = {role: bearer(token_for(await make_user(db_session, role=role), role)) for role in NOT_MARKETING}
    _, mine, _, _, _, theme_task, _ = await _waiting(api, db_session)  # the runner (the theme task's producer) made the theme step's task
    pid = await _make(api, hh, raghav)
    assert (await api.post(f"{PIECES}/{pid}/submit", headers=hh)).status_code == 200  # producer 1: the approver
    await api.post(f"{PIECES}/{pid}/send-back", headers=rh, json={"body": "Fix the date."})  # producer 2: the owner
    pillar = await _pillar_pair(db_session, harika, vinay, title="Pillar", status="in_review")
    pillar.approver_id = raghav
    await db_session.flush()
    assert (await api.post(f"{PIECES}/{pillar.id}/approve", headers=rh)).status_code == 200  # producer 3: the publisher, who is not the owner

    async def kinds(headers):
        got = []
        for box in ("action", "updates"):
            got += [(i["kind"], i["link"]) for i in (await api.get(f"/api/v2/inbox?box={box}", headers=headers)).json()["items"]]
        return sorted(got)

    assert await kinds(vh) == [("piece_approved_make_live", f"/marketing/pieces?tab=ready&piece={pillar.id}")]
    assert ("piece_sent_back", f"/marketing/pieces?tab=review&piece={pid}") in await kinds(hh)
    assert await kinds(rh) == []  # nothing waits on him now: the one he sent back, the one he approved
    assert ("theme_needed", f"/marketing/my-day?task={theme_task}") in await kinds(mine)  # producer 4: the runner's theme task, for its owner
    again = await _make(api, hh, raghav, title="Second")
    await api.post(f"{PIECES}/{again}/submit", headers=hh)
    assert ("piece_to_review", f"/marketing/pieces?tab=review&piece={again}") in await kinds(rh)
    for role, headers in outsiders.items():
        assert await kinds(headers) == [], role  # never for Sales or Partners


# not tested before: the accepted-fail reason and the make-live measure rules


async def test_the_accepted_fail_reason_is_required_stored_in_the_approved_event_and_shown_on_the_piece(api, db_session):
    harika, hh = await _marketer(db_session, name="Harika")
    raghav, rh = await _marketer(db_session, "marketing_head", "Raghav")
    pid = await _make(api, hh, raghav)
    await api.post(f"{PIECES}/{pid}/submit", headers=hh)
    piece = await db_session.get(Piece, uuid.UUID(pid))
    piece.check_verdict, piece.check_raw = "fail", {"checks": [{"id": "C5", "result": "fail"}, {"id": "C1", "result": "pass"}]}
    await db_session.flush()
    refused = await api.post(f"{PIECES}/{pid}/approve", headers=rh)
    assert refused.status_code == 422 and "Why accept the fail?" in refused.text
    assert (await db_session.get(Piece, uuid.UUID(pid))).status == "in_review"  # a refusal changes nothing
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=rh, json={"reason": "The claim is in the signed contract"})).status_code == 200
    stored = await db_session.scalar(select(Event.body).where(Event.piece_id == uuid.UUID(pid), Event.kind == "approved"))
    assert stored == "Accepted with 1 Checker fail: The claim is in the signed contract"
    shown = (await api.get(f"{PIECES}/{pid}", headers=hh)).json()  # on the piece, for anyone who opens it later
    assert shown["accepted_fail"]["reason"] == "The claim is in the signed contract" and shown["accepted_fail"]["by"]["name"] == "Raghav"
    assert [e["body"] for e in shown["events"] if e["kind"] == "approved"] == [stored]
    assert checker_words.line(shown["check_verdict"], shown["check_rows"]) == "Checker: 1 of 2 checks failed"


async def test_make_live_says_where_it_is_now_and_the_measure_starts_only_from_a_link_or_a_send_date(api, db_session):
    url = lambda pid: f"{PIECES}/{pid}/mark-posted"  # noqa: E731
    linked, mine = await _newsletter(api, db_session)
    assert (await api.post(url(linked), headers=mine, json={})).status_code == 422  # no URL and no choice: refused, still approved
    assert (await api.get(f"{PIECES}/{linked}", headers=mine)).json()["status"] == "approved"
    done = (await api.post(url(linked), headers=mine, json={"url": "https://beacon.li/newsletter/nov"})).json()
    assert (done["posted_how"], done["posted_url"], done["measure_note"]) == ("link", "https://beacon.li/newsletter/nov", None) and done["posted_at"]
    brevo, mine_b = await _newsletter(api, db_session)
    sent = (await api.post(url(brevo), headers=mine_b, json={"how": "brevo", "sent_on": "2026-11-10"})).json()
    assert (sent["posted_how"], sent["posted_url"], sent["posted_at"][:10]) == ("brevo", None, "2026-11-10")
    nolink, mine_n = await _newsletter(api, db_session)
    skipped = (await api.post(url(nolink), headers=mine_n, json={"how": "no_link"})).json()
    assert (skipped["posted_how"], skipped["posted_at"], skipped["measure_note"]) == ("no_link", None, "Measure not started: no link")
    await db_session.flush()
    made = await measure_tasks.make_measure_tasks(db_session, datetime(2026, 11, 18))
    titles = (await db_session.scalars(select(tasks.c.title).where(tasks.c.source == measure_tasks.TASK_SOURCE))).all()
    assert made == 1 and len(titles) == 1 and "posted 2026-11-10" in titles[0]  # only the send date started a measure (7 days for a newsletter); the link posted today is not due yet, and no link starts none


import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.usefixtures("old_flow_pieces_listed")  # these tests predate the new-flow-only My day (P1)
