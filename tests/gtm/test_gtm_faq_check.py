"""The daily FAQ check: two approved FAQs a rep answers before going on, in a round robin, marked by meaning, once in 24 hours."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.faq_check import grading, service
from gtm.modules.faq_check.grading import Grade
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_user, token_for

pytestmark = pytest.mark.asyncio

NOW = utc_now_naive()


async def _faq(session, n: int, *, where: str = "sales", status: str = "approved") -> uuid.UUID:
    return await insert_row(
        session, "faq", question=f"Question {n}?", answer=f"Answer {n}.", status=where and status, workspace=where, use_count=0,
        created_at=NOW - timedelta(days=30 - n), updated_at=NOW,
    )  # fmt: skip


async def _rep(session, role: str = "ae"):
    user = await make_user(session, role=role)
    return user, {**bearer(token_for(user, role)), workspace.HEADER: "sales"}


@pytest.fixture
def marked(monkeypatch):
    """Marking replaced by a fixed grade, counting how often it ran."""
    calls = []

    async def fake(session, client, user_id, question, correct, answer):
        calls.append(question)
        return Grade(100 if answer == correct else 60, [] if answer == correct else ["Said the wrong thing."], [] if answer == correct else ["Left out the key point."])

    monkeypatch.setattr(grading, "grade", fake)
    return calls


async def _answer(api, headers, check, right: bool = False):
    answers = [{"faq_id": q["faq_id"], "answer": q["question"].replace("Question", "Answer").replace("?", ".") if right else "something else"} for q in check["questions"]]
    return await api.post(f"/api/v2/faq-check/{check['check_id']}/answer", headers=headers, json={"answers": answers})


async def test_only_reps_are_asked_and_only_when_an_approved_faq_exists(api, db_session):
    _, ae = await _rep(db_session)
    _, admin = await _rep(db_session, "admin")
    await db_session.commit()
    assert (await api.get("/api/v2/faq-check/today", headers=ae)).json() == {"due": False, "check_id": None, "questions": []}  # nothing approved yet
    await _faq(db_session, 1)
    await db_session.commit()
    assert (await api.get("/api/v2/faq-check/today", headers=admin)).json()["due"] is False
    asked = (await api.get("/api/v2/faq-check/today", headers=ae)).json()
    assert asked["due"] is True and [q["question"] for q in asked["questions"]] == ["Question 1?"]
    assert "Answer 1." not in str(asked)  # the approved answer is never sent with the question


async def test_two_questions_a_day_in_order_from_this_workspace_and_approved_only(api, db_session):
    await _faq(db_session, 1)
    await _faq(db_session, 2)
    await _faq(db_session, 3)
    await _faq(db_session, 4, where="partner")
    await _faq(db_session, 5, status="archived")
    _, ae = await _rep(db_session)
    await db_session.commit()
    first = (await api.get("/api/v2/faq-check/today", headers=ae)).json()
    assert [q["question"] for q in first["questions"]] == ["Question 1?", "Question 2?"]
    assert (await api.get("/api/v2/faq-check/today", headers=ae)).json()["check_id"] == first["check_id"]  # not answered: the same two


async def test_answering_marks_by_meaning_shows_theirs_beside_the_correct_one_and_is_kept_once(api, db_session, marked):
    await _faq(db_session, 1)
    await _faq(db_session, 2)
    _, ae = await _rep(db_session)
    await db_session.commit()
    check = (await api.get("/api/v2/faq-check/today", headers=ae)).json()
    blank = await api.post(f"/api/v2/faq-check/{check['check_id']}/answer", headers=ae, json={"answers": [{"faq_id": check["questions"][0]["faq_id"], "answer": "  "}]})
    assert blank.status_code == 422
    done = await _answer(api, ae, check)
    result = done.json()
    assert done.status_code == 200 and result["percent"] == 60
    assert [(i["question"], i["your_answer"], i["correct_answer"], i["match_percent"]) for i in result["items"]] == [
        ("Question 1?", "something else", "Answer 1.", 60), ("Question 2?", "something else", "Answer 2.", 60)]  # fmt: skip
    assert result["items"][0]["mistakes"] == ["Said the wrong thing."] and result["items"][0]["missing"] == ["Left out the key point."]
    again = await _answer(api, ae, check, right=True)  # answered already: shown as it was, not marked a second time
    assert again.json() == result and len(marked) == 2


async def test_a_rep_who_answered_is_not_asked_again_for_24_hours_then_the_round_robin_carries_on_and_starts_again(api, db_session, marked):
    for n in (1, 2, 3):
        await _faq(db_session, n)
    user, ae = await _rep(db_session)
    await db_session.commit()
    check = (await api.get("/api/v2/faq-check/today", headers=ae)).json()
    await _answer(api, ae, check, right=True)
    assert (await api.get("/api/v2/faq-check/today", headers=ae)).json()["due"] is False

    async def a_day_later():
        await db_session.execute(text("UPDATE faq_check SET completed_at = :t WHERE user_id = :u"), {"t": utc_now_naive() - timedelta(hours=25), "u": user})
        await db_session.commit()

    await a_day_later()
    second = (await api.get("/api/v2/faq-check/today", headers=ae)).json()
    assert [q["question"] for q in second["questions"]] == ["Question 3?", "Question 1?"]  # the last one, then round again
    await _answer(api, ae, second, right=True)
    await a_day_later()
    third = (await api.get("/api/v2/faq-check/today", headers=ae)).json()
    assert [q["question"] for q in third["questions"]] == ["Question 2?", "Question 3?"]


async def test_an_answer_that_could_not_be_marked_still_shows_the_correct_one(api, db_session, monkeypatch):
    async def nothing(*args):
        return None

    monkeypatch.setattr(grading, "grade", nothing)
    await _faq(db_session, 1)
    _, ae = await _rep(db_session)
    await db_session.commit()
    check = (await api.get("/api/v2/faq-check/today", headers=ae)).json()
    result = (await _answer(api, ae, check)).json()
    assert result["percent"] is None and result["items"][0]["match_percent"] is None and result["items"][0]["correct_answer"] == "Answer 1."
    assert (await api.get("/api/v2/faq-check/today", headers=ae)).json()["due"] is False  # they still go on, and aren't asked again today


async def test_nobody_answers_for_someone_else(api, db_session, marked):
    await _faq(db_session, 1)
    _, ae = await _rep(db_session)
    _, other = await _rep(db_session)
    await db_session.commit()
    check = (await api.get("/api/v2/faq-check/today", headers=ae)).json()
    assert (await _answer(api, other, check)).status_code == 404


async def test_the_models_reply_is_read_strictly():
    assert grading.read('{"match_percent": 85, "mistakes": ["A"], "missing": []}') == Grade(85, ["A"], [])
    assert grading.read('Here you go: {"match_percent": 140.4, "mistakes": [], "missing": ["B"]}') == Grade(100, [], ["B"])
    assert grading.read('{"match_percent": "high"}') is None and grading.read("no json here") is None


async def test_an_admin_viewing_as_a_rep_neither_starts_nor_answers_that_reps_check(db_session):
    await _faq(db_session, 1)
    rep, _ = await _rep(db_session)
    admin, _ = await _rep(db_session, "admin")
    await db_session.commit()
    viewing = Actor(user_id=rep, email="r@x.test", name="Rep", role="sdr", impersonated_by=admin)
    assert (await service.today(db_session, viewing)).due is False
    assert (await db_session.execute(text("SELECT count(*) FROM faq_check"))).scalar() == 0  # nothing was made for the rep
    own = Actor(user_id=rep, email="r@x.test", name="Rep", role="sdr")
    check = await service.today(db_session, own)
    assert check.due is True
    with pytest.raises(Forbidden):
        await service.answer(db_session, None, viewing, check.check_id, service.FaqCheckAnswers(answers=[]))
