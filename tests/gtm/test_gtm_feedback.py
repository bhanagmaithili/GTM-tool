"""Give feedback: anyone can send it, as themselves, and only the people the rule names can read it."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.feedback import service
from gtm.modules.feedback.models import FeedbackRecord
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord
from gtm.modules.notifications.vocabulary import EVENTS, FEEDBACK_RECEIVED
from gtm.modules.sourcing.models import CommentAudioRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

pytestmark = pytest.mark.asyncio
_REVIEWERS = ("rakesh@beacon.li", "sarthak@beacon.li", "annie@beacon.li")


def _bearer(user_id: uuid.UUID, *, viewing_as: uuid.UUID | None = None) -> dict[str, str]:
    if viewing_as:
        return bearer(token_for(viewing_as, role="ae", impersonated_by=user_id))
    return bearer(token_for(user_id, role="ae"))


async def _people(db_session) -> dict[str, uuid.UUID]:
    found = {email: await make_user(db_session, role="admin", email=email, name=email.split("@")[0].title()) for email in _REVIEWERS}
    found["rep"] = await make_user(db_session, role="ae", email="ada.rep@beacon.li", name="Ada Rep")
    found["other_admin"] = await make_user(db_session, role="sales_head", email="john.head@beacon.li", name="John Head")
    await db_session.flush()
    return found


async def test_the_rule_is_seeded_for_the_three_and_names_the_event(db_session):
    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "feedback_received"))
    assert rule.event == FEEDBACK_RECEIVED and rule.enabled and rule.send_email
    assert rule.recipients["emails"] == list(_REVIEWERS)
    assert FEEDBACK_RECEIVED in EVENTS


async def test_a_rep_sends_it_and_all_three_get_the_bell_and_the_email(api, db_session):
    people = await _people(db_session)
    sent = await api.post("/api/v2/feedback", headers=_bearer(people["rep"]), data={"page": "/deals/abc?tab=x", "text": "  The filter forgets what I picked.  "})
    assert sent.status_code == 201, sent.text

    row = await db_session.get(FeedbackRecord, uuid.UUID(sent.json()["id"]))
    assert row.sender_id == people["rep"] and row.viewing_as_id is None and row.page == "/deals/abc?tab=x"
    assert row.text == "The filter forgets what I picked." and row.status == "new" and row.created_at is not None

    bells = (await db_session.execute(text("SELECT user_id, title, body, action_payload FROM notifications WHERE type = 'feedback_received'"))).all()
    assert {bell.user_id for bell in bells} == {people[email] for email in _REVIEWERS}
    assert bells[0].title == "Feedback from Ada Rep" and bells[0].action_payload == {"url": "/feedback"}

    sends = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == FEEDBACK_RECEIVED))).all()
    assert sorted(send.recipients[0] for send in sends) == sorted(_REVIEWERS)
    assert all(send.status == "pending" and send.subject == "Feedback from Ada Rep" for send in sends)
    assert "sent this from http" in sends[0].body and "The filter forgets" in sends[0].body and "/feedback" in sends[0].body
    # The page is a link that opens, with nothing after it swept into the address.
    assert '/deals/abc?tab=x"' in sends[0].html


async def test_silent_mode_doesnt_stop_it_but_pausing_the_rule_does(api, db_session):
    people = await _people(db_session)
    await db_session.execute(text("UPDATE notification_settings SET intent_silent_mode = true WHERE id = 1"))
    assert (await api.post("/api/v2/feedback", headers=_bearer(people["rep"]), data={"page": "/", "text": "One"})).status_code == 201
    assert len((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == FEEDBACK_RECEIVED))).all()) == 3

    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "feedback_received"))
    rule.enabled = False
    await db_session.flush()
    assert (await api.post("/api/v2/feedback", headers=_bearer(people["rep"]), data={"page": "/", "text": "Two"})).status_code == 201
    assert len((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == FEEDBACK_RECEIVED))).all()) == 3
    assert (await db_session.scalar(text("SELECT count(*) FROM notifications WHERE type = 'feedback_received'"))) == 3
    assert len((await db_session.scalars(select(FeedbackRecord))).all()) == 2


async def test_it_needs_words_or_a_recording(api, db_session):
    people = await _people(db_session)
    empty = await api.post("/api/v2/feedback", headers=_bearer(people["rep"]), data={"page": "/", "text": "   "})
    assert empty.status_code == 422
    assert (await db_session.scalars(select(FeedbackRecord))).first() is None


async def test_viewing_as_a_rep_sends_it_as_the_real_person_and_says_so(api, db_session):
    people = await _people(db_session)
    viewing = _bearer(people["annie@beacon.li"], viewing_as=people["rep"])
    assert (await api.post("/api/v2/inbox/read-all", headers=viewing, params={"box": "action"})).status_code in (403, 404, 405)

    sent = await api.post("/api/v2/feedback", headers=viewing, data={"page": "/my-day", "text": "Reps can't see the button."})
    assert sent.status_code == 201, sent.text
    row = await db_session.get(FeedbackRecord, uuid.UUID(sent.json()["id"]))
    assert row.sender_id == people["annie@beacon.li"] and row.viewing_as_id == people["rep"]
    send = await db_session.scalar(select(NotificationSendRecord).where(NotificationSendRecord.event == FEEDBACK_RECEIVED).limit(1))
    assert send.subject == "Feedback from Annie (viewing as Ada Rep)"

    listed = await api.get("/api/v2/feedback", headers=_bearer(people["rakesh@beacon.li"]))
    item = listed.json()["items"][0]
    assert item["sender"] == "Annie" and item["viewing_as"] == "Ada Rep"


async def test_a_recording_is_kept_written_out_and_playable(api, db_session):
    people = await _people(db_session)
    sent = await api.post("/api/v2/feedback", headers=_bearer(people["rep"]), data={"page": "/deals"}, files={"audio": ("note.webm", b"sound", "audio/webm")})
    assert sent.status_code == 201, sent.text
    row = await db_session.get(FeedbackRecord, uuid.UUID(sent.json()["id"]))
    assert row.transcript_status == "pending" and row.text is None
    stored = (await db_session.execute(select(CommentAudioRecord.data, CommentAudioRecord.uploaded_by_id).where(CommentAudioRecord.id == row.audio_id))).one()
    assert stored.data == b"sound" and stored.uploaded_by_id == people["rep"]
    assert await service.audio_waiting(db_session, utc_now_naive()) == [row.audio_id]
    bell = (await db_session.execute(text("SELECT body FROM notifications WHERE type = 'feedback_received' LIMIT 1"))).scalar_one()
    assert bell == "A voice note."

    played = await api.get(f"/api/v2/feedback/{row.id}/audio", headers=_bearer(people["annie@beacon.li"]))
    assert played.status_code == 200 and played.content == b"sound" and played.headers["content-type"] == "audio/webm"
    assert (await api.get(f"/api/v2/feedback/{row.id}/audio", headers=_bearer(people["rep"]))).status_code == 403

    assert await service.finish_transcript(db_session, row.audio_id, " The filter forgets. ", None) == 1
    await db_session.refresh(row)
    assert row.transcript == "The filter forgets." and row.transcript_status == "done"
    assert await service.audio_waiting(db_session, utc_now_naive()) == []


async def test_a_transcript_that_fails_or_never_comes_keeps_the_recording(api, db_session):
    people = await _people(db_session)
    sent = await api.post("/api/v2/feedback", headers=_bearer(people["rep"]), data={"page": "/deals"}, files={"audio": ("note.webm", b"sound", "audio/webm")})
    row = await db_session.get(FeedbackRecord, uuid.UUID(sent.json()["id"]))

    assert await service.audio_waiting(db_session, utc_now_naive() + timedelta(hours=3)) == []
    await db_session.refresh(row)
    assert row.transcript_status == "failed" and row.transcript_error and row.audio_id is not None
    assert (await api.get(f"/api/v2/feedback/{row.id}/audio", headers=_bearer(people["annie@beacon.li"]))).status_code == 200


async def test_only_the_people_on_the_rule_see_it_and_not_through_view_as(api, db_session):
    people = await _people(db_session)
    await api.post("/api/v2/feedback", headers=_bearer(people["rep"]), data={"page": "/", "text": "Mine"})

    for who in ("rep", "other_admin"):
        assert (await api.get("/api/v2/feedback", headers=_bearer(people[who]))).status_code == 403
        assert (await api.get("/api/v2/feedback/summary", headers=_bearer(people[who]))).json() == {"can_review": False, "new": 0}
    assert (await api.get("/api/v2/feedback", headers=_bearer(people["annie@beacon.li"]))).status_code == 200
    assert (await api.get("/api/v2/feedback/summary", headers=_bearer(people["annie@beacon.li"]))).json() == {"can_review": True, "new": 1}

    # John, admin-level, viewing as Annie doesn't get her page.
    viewing = _bearer(people["other_admin"], viewing_as=people["annie@beacon.li"])
    assert (await api.get("/api/v2/feedback", headers=viewing)).status_code == 403
    assert (await api.get("/api/v2/feedback/summary", headers=viewing)).json()["can_review"] is False


async def test_adding_someone_to_the_rule_opens_the_page_to_them(api, db_session):
    people = await _people(db_session)
    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "feedback_received"))
    rule.recipients = {"emails": [*_REVIEWERS, "john.head@beacon.li"]}
    await db_session.flush()
    assert (await api.get("/api/v2/feedback", headers=_bearer(people["other_admin"]))).status_code == 200


async def test_status_and_note_are_saved_with_who_and_when(api, db_session):
    people = await _people(db_session)
    sent = await api.post("/api/v2/feedback", headers=_bearer(people["rep"]), data={"page": "/", "text": "Mine"})
    item_id = sent.json()["id"]
    annie = _bearer(people["annie@beacon.li"])

    changed = await api.patch(f"/api/v2/feedback/{item_id}", headers=annie, json={"status": "in_progress", "note": " Looking at it. "})
    assert changed.status_code == 200, changed.text
    assert changed.json()["status"] == "in_progress" and changed.json()["note"] == "Looking at it." and changed.json()["handled_by"] == "Annie"

    # A status change alone leaves the note alone, and a blank note clears it.
    assert (await api.patch(f"/api/v2/feedback/{item_id}", headers=annie, json={"status": "done"})).json()["note"] == "Looking at it."
    assert (await api.patch(f"/api/v2/feedback/{item_id}", headers=annie, json={"note": ""})).json()["note"] is None

    assert (await api.patch(f"/api/v2/feedback/{item_id}", headers=_bearer(people["rep"]), json={"status": "done"})).status_code == 403
    assert (await api.patch(f"/api/v2/feedback/{uuid.uuid4()}", headers=annie, json={"status": "done"})).status_code == 404
    assert (await api.patch(f"/api/v2/feedback/{item_id}", headers=annie, json={"status": "lost"})).status_code == 422


async def test_the_page_lists_everything_newest_first_and_filters(api, db_session):
    people = await _people(db_session)
    now = utc_now_naive()
    for index, status in enumerate(("new", "in_progress", "done", "new")):
        db_session.add(FeedbackRecord(id=uuid.uuid4(), sender_id=people["rep"], page="/", text=f"Number {index}", status=status, created_at=now + timedelta(minutes=index)))
    await db_session.flush()
    rakesh = _bearer(people["rakesh@beacon.li"])

    everything = (await api.get("/api/v2/feedback", headers=rakesh)).json()
    assert [item["text"] for item in everything["items"]] == ["Number 3", "Number 2", "Number 1", "Number 0"]
    assert everything["total"] == 4 and everything["counts"] == {"new": 2, "in_progress": 1, "done": 1}

    filtered = (await api.get("/api/v2/feedback", headers=rakesh, params={"status": "new"})).json()
    assert [item["text"] for item in filtered["items"]] == ["Number 3", "Number 0"]
    assert filtered["total"] == 2 and filtered["counts"]["done"] == 1

    second = (await api.get("/api/v2/feedback", headers=rakesh, params={"limit": 1, "offset": 1})).json()
    assert [item["text"] for item in second["items"]] == ["Number 2"] and second["total"] == 4


async def test_the_bell_opens_the_feedback_page(api, db_session):
    people = await _people(db_session)
    await api.post("/api/v2/feedback", headers=_bearer(people["rep"]), data={"page": "/", "text": "Mine"})
    inbox = (await api.get("/api/v2/inbox", headers=_bearer(people["sarthak@beacon.li"]), params={"box": "action"})).json()
    item = next(found for found in inbox["items"] if found["kind"] == "feedback_received")
    assert item["link"] == "/feedback" and item["kind_label"] == "Feedback" and item["body"] == "Mine"
