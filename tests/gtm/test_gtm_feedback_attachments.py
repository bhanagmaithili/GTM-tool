"""Screenshots and screen recordings on feedback: checked by their first bytes, one file a request, seen only by the board."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.feedback import attachments
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

pytestmark = pytest.mark.asyncio
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 64
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
MOV = b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 64
WEBM = b"\x1a\x45\xdf\xa3" + b"\x42\x82\x84webm" + b"\x00" * 64


async def _setup(db_session):
    rep = await make_user(db_session, role="ae", email="ada.rep@beacon.li", name="Ada Rep")
    other = await make_user(db_session, role="ae", email="sam.other@beacon.li", name="Sam Other")
    reviewer = await make_user(db_session, role="admin", email="annie@beacon.li", name="Annie")  # on the board to look
    approver = await make_user(db_session, role="ceo", email="rakesh@beacon.li", name="Rakesh")  # and to review
    await db_session.flush()
    return {"rep": rep, "other": other, "reviewer": reviewer, "approver": approver}


def _h(user, role="ae"):
    return bearer(token_for(user, role=role))


async def _send(api, user) -> str:
    sent = await api.post("/api/v2/feedback", headers=_h(user), data={"page": "/deals", "text": "The filter forgets what I picked."})
    assert sent.status_code == 201, sent.text
    return sent.json()["id"]


async def _attach(api, user, feedback_id, data, name="shot.png", role="ae"):
    files = {"file": (name, data, "application/octet-stream")}
    return await api.post(f"/api/v2/feedback/{feedback_id}/attachments", headers=_h(user, role), files=files)


def test_a_file_is_known_by_its_first_bytes_and_by_nothing_else():
    assert [attachments.sniff(data) for data in (PNG, JPEG, WEBP, MP4, MOV, WEBM)] == [
        ("image", "image/png"), ("image", "image/jpeg"), ("image", "image/webp"), ("video", "video/mp4"), ("video", "video/quicktime"), ("video", "video/webm"),
    ]
    for data in (b"<html><script>alert(1)</script></html>", b"MZ\x90\x00" + b"\x00" * 64, b"%PDF-1.7", b"GIF89a" + b"\x00" * 64, b"", b"\x1a\x45\xdf\xa3" + b"\x00" * 64):
        assert attachments.sniff(data) is None
    assert attachments.clean_name("../../etc/pass wd.png", "image/png") == "pass wd.png" and attachments.clean_name("", "video/mp4") == "recording"
    assert attachments.clean_name('a"b<c>.png', "image/png") == "abc.png"


async def test_the_sender_attaches_one_file_a_request_and_the_board_sees_them_in_the_list(api, db_session):
    people = await _setup(db_session)
    feedback_id = await _send(api, people["rep"])
    first = await _attach(api, people["rep"], feedback_id, PNG, "Filter bug.png")
    assert first.status_code == 201, first.text
    assert (first.json()["kind"], first.json()["content_type"], first.json()["filename"]) == ("image", "image/png", "Filter bug.png")
    second = await _attach(api, people["rep"], feedback_id, MP4, "walkthrough.mp4")
    assert second.json()["kind"] == "video"

    listed = (await api.get("/api/v2/feedback?tab=review", headers=_h(people["reviewer"], "admin"))).json()["items"][0]
    assert [(a["filename"], a["kind"]) for a in listed["attachments"]] == [("Filter bug.png", "image"), ("walkthrough.mp4", "video")]
    # No bytes in the list, only what's needed to draw the row.
    assert "data" not in listed["attachments"][0] and PNG.hex() not in str(listed)


async def test_what_isnt_a_screenshot_or_a_recording_is_refused_whatever_it_says_it_is(api, db_session):
    people = await _setup(db_session)
    feedback_id = await _send(api, people["rep"])
    page = await api.post(f"/api/v2/feedback/{feedback_id}/attachments", headers=_h(people["rep"]), files={"file": ("shot.png", b"<html><script>alert(1)</script></html>", "image/png")})
    assert page.status_code == 422
    exe = await _attach(api, people["rep"], feedback_id, b"MZ\x90\x00" + b"\x00" * 64, "tool.mp4")
    assert exe.status_code == 422
    big = await _attach(api, people["rep"], feedback_id, PNG + b"\x00" * attachments.MAX_IMAGE_BYTES)
    assert big.status_code == 422 and "10 MB" in big.text
    for _ in range(attachments.MAX_FILES):
        assert (await _attach(api, people["rep"], feedback_id, WEBP)).status_code == 201
    assert (await _attach(api, people["rep"], feedback_id, WEBP)).status_code == 422  # a sixth


async def test_only_the_board_opens_a_file_and_only_as_the_type_it_is(api, db_session):
    people = await _setup(db_session)
    feedback_id = await _send(api, people["rep"])
    made = (await _attach(api, people["rep"], feedback_id, PNG, 'evil"name.png')).json()
    url = f"/api/v2/feedback/{feedback_id}/attachments/{made['id']}"
    opened = await api.get(url, headers=_h(people["reviewer"], "admin"))
    assert opened.status_code == 200 and opened.content == PNG and opened.headers["content-type"] == "image/png"
    assert opened.headers["x-content-type-options"] == "nosniff" and "sandbox" in opened.headers["content-security-policy"] and '"' not in opened.headers["content-disposition"].split("filename=")[1].strip('"')
    # Not the person who sent it, nor anyone else off the board, and nobody signed out.
    assert (await api.get(url, headers=_h(people["rep"]))).status_code == 403
    assert (await api.get(url, headers=_h(people["other"]))).status_code == 403
    assert (await api.get(url)).status_code in (401, 403)


async def test_someone_else_cant_add_and_the_sender_only_for_a_while(api, db_session):
    people = await _setup(db_session)
    feedback_id = await _send(api, people["rep"])
    assert (await _attach(api, people["other"], feedback_id, PNG)).status_code == 404  # not theirs
    assert (await _attach(api, people["reviewer"], feedback_id, PNG, role="admin")).status_code == 201  # the board's people, any time
    await db_session.execute(text("UPDATE feedback SET created_at = :at WHERE id = :id"), {"at": utc_now_naive() - timedelta(hours=2), "id": uuid.UUID(feedback_id)})
    await db_session.commit()
    assert (await _attach(api, people["rep"], feedback_id, PNG)).status_code == 404  # too late for the sender
    assert (await _attach(api, people["reviewer"], feedback_id, PNG, role="admin")).status_code == 201


async def test_a_reviewer_can_remove_a_file_and_it_is_gone(api, db_session):
    people = await _setup(db_session)
    feedback_id = await _send(api, people["rep"])
    made = (await _attach(api, people["rep"], feedback_id, PNG)).json()
    assert (await api.delete(f"/api/v2/feedback/{feedback_id}/attachments/{made['id']}", headers=_h(people["other"]))).status_code == 404
    assert (await api.delete(f"/api/v2/feedback/{feedback_id}/attachments/{made['id']}", headers=_h(people["reviewer"], "admin"))).status_code == 404  # looking isn't reviewing
    assert (await api.delete(f"/api/v2/feedback/{feedback_id}/attachments/{made['id']}", headers=_h(people["approver"], "ceo"))).status_code == 204
    assert (await api.get(f"/api/v2/feedback/{feedback_id}/attachments/{made['id']}", headers=_h(people["approver"], "ceo"))).status_code == 404
