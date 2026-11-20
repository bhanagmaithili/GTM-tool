"""The Review & send queues: one source for rows and counts (content/queues.py), hidden test titles, the publisher, and that Sales' review queue does not depend on it."""
from __future__ import annotations

import pathlib
import uuid
from datetime import date

import pytest

from gtm.modules.content import queues
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord, ContentSequenceRecord, ContentStepRecord
from tests.gtm.factories import make_user

ROOT = pathlib.Path(__file__).resolve().parents[2] / "gtm"


def _piece(title="A post", status="draft", author=None, owner=None, approver=None, **more):
    return Piece(id=uuid.uuid4(), kind="post", title=title, body="b", status=status, author_id=author, owner_id=owner, approver_id=approver, **more)


async def _people(db_session):
    return {n: await make_user(db_session, role=r, name=n) for n, r in (("author", "marketing"), ("approver", "marketing"), ("publisher", "marketing"), ("head", "marketing_head"))}


async def _seed(db_session, u):
    a, ap, pub, head = u["author"], u["approver"], u["publisher"], u["head"]
    db_session.add_all([
        _piece("d1", "draft", a, a), _piece("r1", "in_review", a, ap, ap), _piece("r2", "in_review", a, head, head), _piece("b1", "sent_back", a, a, ap),
        _piece("ok1", "approved", a, a, ap), _piece("ok2", "approved", pub, pub, ap),
        _piece("[TEST] r", "in_review", a, ap, ap), _piece("TEST-VERIFY x", "approved", a, a), _piece("TEST draft", "draft", a, a)])
    await db_session.flush()


async def test_counts_equal_rows_for_every_role(db_session):
    u = await _people(db_session)
    await _seed(db_session, u)
    for who in u.values():
        got = await queues.counts(db_session, who)
        for tab in queues.TABS:
            assert got[tab] == len(await queues.rows(db_session, who, tab)), (who, tab)
    assert await queues.to_approve_count(db_session, u["approver"]) == 1 == len(await queues.to_approve(db_session, u["approver"]))
    assert [p.title for p in await queues.to_approve(db_session, u["head"])] == ["r2"]
    assert {p.title for p in await queues.waiting_on_me(db_session, u["author"])} == {"d1", "b1"}
    assert {p.title for p in await queues.ready_to_make_live(db_session, u["author"])} == {"ok1"}
    assert {p.title for p in await queues.my_drafts(db_session, u["author"])} == {"d1", "b1"}  # only pieces still being written: not in review (r1, r2), not approved (ok1)
    assert len(await queues.all_pieces(db_session, u["head"])) == 6
    assert (await queues.counts(db_session, uuid.uuid4())) == {t: 0 for t in queues.TABS} | {"all": 6}  # anyone gets a full set of numbers


@pytest.mark.parametrize("title,hidden", [("[TEST] x", True), ("TEST", True), ("TEST-VERIFY run", True), ("  [TEST]", True), ("Testing the flow", False), ("Test results for G2", False), ("A TEST post", False), ("", False), (None, False)])
async def test_test_titles_are_hidden_the_same_in_python_and_sql(db_session, title, hidden):
    assert queues.is_test_title(title) is hidden
    who = await make_user(db_session, role="marketing")
    db_session.add(_piece(title or "x", "in_review", who, who, who))
    if title:
        await db_session.flush()
        assert (await queues.count(db_session, who, "to_approve") == 0) is hidden


async def test_the_publisher_is_the_make_live_steps_person_else_the_owner(db_session):
    harika, vinay = await make_user(db_session, role="marketing", name="Harika"), await make_user(db_session, role="marketing", name="Vinay")
    pillar, sites = _piece("Pillar", "approved", harika, harika), _piece("Review sites", "approved", vinay, vinay)
    plain = _piece("Plain", "approved", harika, harika)
    db_session.add_all([pillar, sites, plain])
    await db_session.flush()
    seq = ContentSequenceRecord(name="Pillar pages", channel="Pillar pages", piece_kind="page", status="approved", interval_days=14, start_date=date(2026, 11, 20), owner_id=harika)
    db_session.add(seq)
    await db_session.flush()
    db_session.add_all([ContentStepRecord(sequence_id=seq.id, position=1, kind="agent"), ContentStepRecord(sequence_id=seq.id, position=2, kind="publish", user_id=vinay),
                        ContentRunRecord(sequence_id=seq.id, period_start=date(2026, 11, 20), piece_id=pillar.id)])
    await db_session.flush()
    assert await queues.publisher_of(db_session, pillar) == vinay
    assert await queues.publisher_of(db_session, plain) == harika
    assert {p.title for p in await queues.ready_to_make_live(db_session, vinay)} == {"Pillar", "Review sites"}
    assert await queues.ready_to_make_live(db_session, harika) == [plain]  # Pillar left Harika's tab; only a piece with no make-live step stays with its owner
    assert (await queues.counts(db_session, vinay))["ready_to_make_live"] == 2


def test_sales_and_partner_review_send_does_not_use_the_marketing_queues():
    for path in (ROOT / "modules" / "outreach").rglob("*.py"):
        text = path.read_text()
        assert "content.queues" not in text and "from gtm.modules.content import queues" not in text, path
    assert not (ROOT / "modules" / "outreach" / "queues.py").read_text().count("content") if (ROOT / "modules" / "outreach" / "queues.py").exists() else True
