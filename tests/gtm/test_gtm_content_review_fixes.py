"""Review & send fixes (branch B): tab counts equal rows for everyone, an empty draft is refused, a failed Checker needs a reason to approve, and Make live without a link says what starts the measure."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord, ContentSequenceRecord, ContentStepRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

PIECES = "/api/v2/content-pieces"
MARKETING = {workspace.HEADER: "marketing"}


async def _marketer(session, role="marketing", name=None):
    user = await make_user(session, role=role, **({"name": name} if name else {}))
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _make(api, headers, approver, **extra):
    made = await api.post(PIECES, headers=headers, json={"title": "Encore launch post", "kind": "post", "body": "We are at **Encore**.", "approver_id": str(approver), "channel": "LinkedIn company page", **extra})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def _approved(api, db_session, **extra):
    author, mine = await _marketer(db_session, name="Harika")
    approver, theirs = await _marketer(db_session, "marketing_head", name="Raghav")
    pid = await _make(api, mine, approver, **extra)
    assert (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).status_code == 200
    return pid, author, mine, approver, theirs


async def test_every_tab_count_equals_its_rows_for_author_approver_publisher_and_head(api, db_session):
    author, mine = await _marketer(db_session, name="Harika")
    approver, theirs = await _marketer(db_session, name="Raghav")
    publisher, theirs_pub = await _marketer(db_session, name="Vinay")
    head, theirs_head = await _marketer(db_session, "marketing_head", name="Head")
    a = await _make(api, mine, approver, title="One")
    await api.post(f"{PIECES}/{a}/submit", headers=mine)
    b = await _make(api, mine, approver, title="Two")
    await api.post(f"{PIECES}/{b}/submit", headers=mine)
    await api.post(f"{PIECES}/{b}/approve", headers=theirs)
    await _make(api, mine, approver, title="[TEST] hidden")
    await _make(api, mine, approver, title="Draft three")
    seq = ContentSequenceRecord(name="Pillar pages", channel="Pillar pages", piece_kind="post", status="approved", interval_days=14, start_date=date(2026, 11, 20), owner_id=author)
    db_session.add(seq)
    await db_session.flush()
    db_session.add_all([ContentStepRecord(sequence_id=seq.id, position=1, kind="publish", user_id=publisher), ContentRunRecord(sequence_id=seq.id, period_start=date(2026, 11, 20), piece_id=uuid.UUID(b))])
    await db_session.flush()
    scopes = {"mine": "waiting_on_me", "approving": "approving", "ready": "ready_to_make_live", "authored": "my_drafts", "all": "all"}
    seen = {}
    for who, headers in (("author", mine), ("approver", theirs), ("publisher", theirs_pub), ("head", theirs_head)):
        counts = (await api.get(f"{PIECES}/counts", headers=headers)).json()
        for scope, key in scopes.items():
            rows = (await api.get(PIECES, headers=headers, params={"scope": scope})).json()
            assert counts[key] == len(rows), (who, scope)
            assert all(not r["title"].startswith("[TEST]") for r in rows)
        seen[who] = counts
    assert seen["approver"]["approving"] == 1 and seen["publisher"]["ready_to_make_live"] == 1 and seen["author"]["ready_to_make_live"] == 0 and seen["head"]["all"] == 3
    ready = (await api.get(PIECES, headers=theirs_pub, params={"scope": "ready"})).json()[0]
    assert ready["can_post"] and ready["publisher"]["name"] == "Vinay" and ready["next_step"].startswith("approved by Raghav · next step: you make it live")


async def test_next_step_words_for_the_viewer(api, db_session):
    pid, author, mine, approver, theirs = await _approved(api, db_session)
    mine_row = next(r for r in (await api.get(PIECES, headers=mine, params={"scope": "all"})).json() if r["id"] == pid)  # in review: not a draft any more, so not in My drafts
    their_row = (await api.get(PIECES, headers=theirs, params={"scope": "approving"})).json()[0]
    assert mine_row["next_step"] == "waiting on Raghav: approval" and their_row["next_step"] == "waiting on you: approval"
    draft = await _make(api, mine, approver, title="Fresh", body="")
    row = next(r for r in (await api.get(PIECES, headers=mine)).json() if r["id"] == draft)
    assert row["next_step"] == "next step: write the draft"


async def test_an_empty_draft_cannot_be_sent_for_review_and_a_pipeline_draft_waits_for_the_checker(api, db_session):
    author, mine = await _marketer(db_session)
    approver, _ = await _marketer(db_session, "marketing_head")
    empty = await _make(api, mine, approver, body="   ")
    refused = await api.post(f"{PIECES}/{empty}/submit", headers=mine)
    assert refused.status_code == 422 and "No draft yet" in refused.text
    drafted = await _make(api, mine, approver, title="Agent made")
    seq = ContentSequenceRecord(name="Newsletter", channel="Newsletter", piece_kind="post", status="approved", interval_days=14, start_date=date(2026, 11, 20), owner_id=author)
    db_session.add(seq)
    await db_session.flush()
    db_session.add(ContentRunRecord(sequence_id=seq.id, period_start=date(2026, 11, 20), piece_id=uuid.UUID(drafted), agent_state="drafted"))
    await db_session.flush()
    detail = (await api.get(f"{PIECES}/{drafted}", headers=mine)).json()
    assert detail["checker_applies"] is True
    refused = await api.post(f"{PIECES}/{drafted}/submit", headers=mine)
    assert refused.status_code == 422 and "Checker" in refused.text
    piece = await db_session.get(Piece, uuid.UUID(drafted))
    piece.check_verdict, piece.check_at = "pass", datetime(2026, 11, 20, 4, 0)
    await db_session.flush()
    assert (await api.post(f"{PIECES}/{drafted}/submit", headers=mine)).status_code == 200


async def test_an_empty_piece_links_to_the_theme_task(api, db_session):
    author, mine = await _marketer(db_session)
    approver, _ = await _marketer(db_session, "marketing_head")
    pid = await _make(api, mine, approver, body="")
    seq = ContentSequenceRecord(name="Newsletter", channel="Newsletter", piece_kind="post", status="approved", interval_days=14, start_date=date(2026, 11, 20), owner_id=author)
    db_session.add(seq)
    await db_session.flush()
    step = ContentStepRecord(sequence_id=seq.id, position=1, kind="theme_request", user_id=author)
    run = ContentRunRecord(sequence_id=seq.id, period_start=date(2026, 11, 20), piece_id=uuid.UUID(pid))
    db_session.add_all([step, run])
    await db_session.flush()
    assert (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["theme_task_id"] is None  # no task yet: no link
    task_id = uuid.uuid4()
    await db_session.execute(text("INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, system_key, assigned_to_id, workspace, created_at, updated_at) VALUES (:i, 'marketing', :i, 'manual', 'Give the theme', 'open', 'medium', 'content_sequence', :k, :u, 'marketing', now(), now())"), {"i": task_id, "k": f"content_run:{run.id}:{step.id}", "u": author})
    assert (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["theme_task_id"] == str(task_id)


async def test_approving_a_failed_checker_needs_a_reason_and_keeps_it(api, db_session):
    pid, author, mine, approver, theirs = await _approved(api, db_session)
    piece = await db_session.get(Piece, uuid.UUID(pid))
    piece.check_verdict, piece.check_issues = "fail", [{"rule": "C7", "excerpt": "", "severity": "high", "fix": "Cut the claim"}]
    await db_session.flush()
    refused = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert refused.status_code == 422 and "Why accept the fail" in refused.text
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=theirs, json={"reason": "  "})).status_code == 422
    done = (await api.post(f"{PIECES}/{pid}/approve", headers=theirs, json={"reason": "The claim is in the contract"})).json()
    assert done["status"] == "approved" and done["accepted_fail"] == {"count": 1, "reason": "The claim is in the contract", "by": {"id": str(approver), "name": "Raghav"}}
    body = (await db_session.scalar(select(Event.body).where(Event.piece_id == uuid.UUID(pid), Event.kind == "approved")))
    assert body == "Accepted with 1 Checker fail: The claim is in the contract"
    row = (await api.get(PIECES, headers=mine, params={"scope": "mine"})).json()
    assert row == [] or all(r["id"] != pid for r in row)  # approved: it left Waiting on me
    ready = next(r for r in (await api.get(PIECES, headers=mine, params={"scope": "ready"})).json() if r["id"] == pid)  # approved: Ready to make live (not My drafts)
    assert ready["next_step"].startswith("approved by Raghav, accepted with 1 Checker fail")


async def test_approving_without_a_fail_is_unchanged(api, db_session):
    pid, _, _, _, theirs = await _approved(api, db_session)
    done = (await api.post(f"{PIECES}/{pid}/approve", headers=theirs)).json()
    assert done["status"] == "approved" and done["accepted_fail"] is None
    assert await db_session.scalar(select(Event.body).where(Event.piece_id == uuid.UUID(pid), Event.kind == "approved")) is None


async def _newsletter(api, db_session):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    pid = await _make(api, mine, approver, kind="newsletter", title="November newsletter", channel="Newsletter")
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    return pid, mine


async def test_make_live_truth_table(api, db_session):
    pid, mine = await _newsletter(api, db_session)
    url = f"{PIECES}/{pid}/mark-posted"
    assert (await api.post(url, headers=mine, json={})).status_code == 422  # a newsletter with no link and no explicit choice is refused
    assert (await api.post(url, headers=mine, json={"how": "link"})).status_code == 422
    future = (date.today() + timedelta(days=3)).isoformat()
    assert (await api.post(url, headers=mine, json={"how": "brevo", "sent_on": future})).status_code == 422
    done = (await api.post(url, headers=mine, json={"how": "brevo", "sent_on": "2026-11-18"})).json()
    assert (done["status"], done["posted_url"], done["asset_id"], done["posted_how"], done["posted_at"][:10], done["measure_note"]) == ("posted", None, None, "brevo", "2026-11-18", None)


async def test_posted_with_no_link_starts_no_measure(api, db_session):
    pid, mine = await _newsletter(api, db_session)
    done = (await api.post(f"{PIECES}/{pid}/mark-posted", headers=mine, json={"how": "no_link"})).json()
    assert (done["status"], done["posted_url"], done["posted_at"], done["posted_how"], done["measure_note"]) == ("posted", None, None, "no_link", "Measure not started: no link")  # the measure counts from posted_at, which stays empty


async def test_brevo_is_only_for_a_newsletter_and_a_link_still_starts_the_measure(api, db_session):
    pid, author, mine, approver, theirs = await _approved(api, db_session)
    await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    url = f"{PIECES}/{pid}/mark-posted"
    assert (await api.post(url, headers=mine, json={"how": "brevo"})).status_code == 422
    done = (await api.post(url, headers=mine, json={"url": "https://www.linkedin.com/posts/x"})).json()
    assert (done["posted_how"], done["posted_at"] is not None, done["asset_id"] is not None) == ("link", True, True)


async def test_the_publisher_who_is_not_the_author_may_mark_it_posted(api, db_session):
    pid, author, mine, approver, theirs = await _approved(api, db_session)
    await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    vinay, theirs_pub = await _marketer(db_session, name="Vinay")
    seq = ContentSequenceRecord(name="Pillar pages", channel="x", piece_kind="post", status="approved", interval_days=14, start_date=date(2026, 11, 20), owner_id=author)
    db_session.add(seq)
    await db_session.flush()
    db_session.add_all([ContentStepRecord(sequence_id=seq.id, position=1, kind="publish", user_id=vinay), ContentRunRecord(sequence_id=seq.id, period_start=date(2026, 11, 20), piece_id=uuid.UUID(pid))])
    await db_session.flush()
    assert (await api.get(f"{PIECES}/{pid}", headers=theirs_pub)).json()["can_post"] is True
    assert (await api.post(f"{PIECES}/{pid}/mark-posted", headers=theirs_pub, json={"how": "no_link"})).status_code == 200


async def test_history_names_a_person_or_the_sequence(api, db_session):
    pid, author, mine, approver, theirs = await _approved(api, db_session)
    seq = ContentSequenceRecord(name="Newsletter", channel="x", piece_kind="post", status="approved", interval_days=14, start_date=date(2026, 11, 20), owner_id=author)
    db_session.add(seq)
    await db_session.flush()
    db_session.add(ContentRunRecord(sequence_id=seq.id, period_start=date(2026, 11, 20), piece_id=uuid.UUID(pid)))
    db_session.add(Event(piece_id=uuid.UUID(pid), kind="edited", by_id=None, body=None, created_at=datetime(2026, 11, 20, 5, 0)))
    await db_session.flush()
    labels = [e["by_label"] for e in (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["events"]]
    assert "The Newsletter sequence" in labels and "Harika" in labels and "Someone" not in labels


async def test_marketing_actions_do_not_change_what_sales_review_and_send_returns(api, db_session):
    sales = await make_user(db_session, role="ae")
    sales_headers = bearer(token_for(sales, "ae"))
    before = (await api.get("/api/v2/outreach/review/count", headers=sales_headers)).json()
    pid, _, mine, _, theirs = await _approved(api, db_session)
    await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    await api.post(f"{PIECES}/{pid}/mark-posted", headers=mine, json={"how": "no_link"})
    assert (await api.get("/api/v2/outreach/review/count", headers=sales_headers)).json() == before
    assert (await api.get(PIECES, headers=sales_headers)).status_code == 403  # Sales never reads Marketing's pieces


def test_the_outreach_module_does_not_import_the_marketing_review_pieces():
    import pathlib

    for path in (pathlib.Path(__file__).resolve().parents[2] / "gtm" / "modules" / "outreach").rglob("*.py"):
        text_ = path.read_text()
        for name in ("content.piece_extras", "content.make_live", "content.next_step", "content.service", "content.queues"):
            assert name not in text_, (path, name)
