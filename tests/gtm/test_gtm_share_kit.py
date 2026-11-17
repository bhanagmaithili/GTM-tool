"""Employee share kit (B14): everyone reads it read-only, each person gets their own tracked link, I shared it counts once per person and by team, only Marketing edits, and Post to Chat goes only to the named space and only when pressed (no real post in tests)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import text

from gtm.integrations import google_chat
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import service as sequence_service
from gtm.modules.notifications.models import ChatSpaceRecord
from gtm.platform import workspace
from gtm.platform.secrets import seal
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/share-kit"
WEBHOOK = "https://chat.googleapis.com/v1/spaces/AAAA/messages?key=k&token=t"


async def _marketer(session, role="marketing", name=None):
    user = await make_user(session, role=role, name=name)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _staff(session, role="ae", name=None):
    user = await make_user(session, role=role, name=name)
    return user, bearer(token_for(user, role))


async def _piece(session, status="approved", **over):
    now = datetime(2026, 11, 16, 9)
    piece = ContentPieceRecord(id=uuid.uuid4(), kind="share_kit", title="Our launch post", body="We shipped it.", link="https://beacon.li/launch?ref=x", status=status, created_at=now, updated_at=now, **over)
    session.add(piece)
    await session.commit()
    return piece


async def test_only_an_approved_piece_goes_in_and_only_marketing_adds(api, db_session):
    _, marketing = await _marketer(db_session)
    _, staff = await _staff(db_session)
    draft, approved = await _piece(db_session, "draft"), await _piece(db_session)

    assert (await api.post(URL, headers=staff, json={"piece_id": str(approved.id)})).status_code == 403
    assert (await api.post(URL, headers=marketing, json={"piece_id": str(draft.id)})).status_code == 409
    made = await api.post(URL, headers=marketing, json={"piece_id": str(approved.id)})
    assert made.status_code == 201, made.text
    assert made.json()["title"] == "Our launch post" and made.json()["text"] == "We shipped it." and made.json()["link"] == "https://beacon.li/launch?ref=x"
    assert (await api.patch(f"{URL}/{made.json()['id']}", headers=staff, json={"title": "x"})).status_code == 403
    # the words were approved with the piece: editing them in the kit is refused (edit the piece and add it again), the title and link stay editable
    assert (await api.patch(f"{URL}/{made.json()['id']}", headers=marketing, json={"text": "Something else."})).status_code == 422
    assert (await api.patch(f"{URL}/{made.json()['id']}", headers=marketing, json={"text": "We shipped it.", "title": "Launch"})).status_code == 200


async def test_staff_read_it_with_their_own_tracked_link_and_archived_items_are_hidden(api, db_session):
    _, marketing = await _marketer(db_session)
    _, asha = await _staff(db_session, name="Asha Rao")
    _, ben = await _staff(db_session, role="sdr", name="Ben Lee")
    item = (await api.post(URL, headers=marketing, json={"piece_id": str((await _piece(db_session)).id), "campaign": "Launch Week"})).json()

    mine = (await api.get(URL, headers=asha)).json()
    assert mine["can_edit"] is False and mine["chat_space_name"] is None and len(mine["items"]) == 1
    link = mine["items"][0]["my_link"]
    assert "ref=x" in link and "utm_source=share" in link and "utm_medium=employee" in link and "utm_campaign=launch-week" in link and "-by-asha-rao" in link
    assert "-by-ben-lee" in (await api.get(URL, headers=ben)).json()["items"][0]["my_link"] and link != (await api.get(URL, headers=ben)).json()["items"][0]["my_link"]

    assert (await api.patch(f"{URL}/{item['id']}", headers=marketing, json={"status": "archived"})).status_code == 200
    assert (await api.get(URL, headers=asha)).json()["items"] == []
    assert len((await api.get(URL, headers=marketing)).json()["items"]) == 1  # marketing still sees it, to put it back
    assert (await api.post(f"{URL}/{item['id']}/clicks", headers=asha, json={"kind": "copy"})).status_code == 409


async def test_i_shared_it_counts_once_per_person_and_is_tallied_by_team(api, db_session):
    _, marketing = await _marketer(db_session)
    _, ae1 = await _staff(db_session)
    _, ae2 = await _staff(db_session)
    _, sdr = await _staff(db_session, role="sdr")
    item = (await api.post(URL, headers=marketing, json={"piece_id": str((await _piece(db_session)).id)})).json()
    click = f"{URL}/{item['id']}/clicks"

    for headers in (ae1, ae1, ae2, sdr):
        assert (await api.post(click, headers=headers, json={"kind": "shared"})).status_code == 200
    for headers in (ae1, ae1, sdr):
        await api.post(click, headers=headers, json={"kind": "copy"})
    assert (await api.post(click, headers=ae1, json={"kind": "shared"})).json()["i_shared"] is True

    assert (await api.get(f"{URL}/summary", headers=ae1)).status_code == 403
    teams = {t["team"]: t for t in (await api.get(f"{URL}/summary", headers=marketing)).json()["teams"]}
    assert (teams["ae"]["shared_people"], teams["ae"]["copies"]) == (2, 2) and (teams["sdr"]["shared_people"], teams["sdr"]["copies"]) == (1, 1)


async def test_post_to_chat_needs_a_named_space_posts_only_when_pressed_and_never_in_tests(api, db_session, monkeypatch):
    sent: list[str] = []

    async def fake_post(url, body):
        sent.append(body)

    monkeypatch.setattr(google_chat, "post", fake_post)
    monkeypatch.setattr(google_chat, "allowed_here", lambda url: True)
    _, marketing = await _marketer(db_session)
    _, admin = await _marketer(db_session, role="admin")
    item = (await api.post(URL, headers=marketing, json={"piece_id": str((await _piece(db_session)).id)})).json()
    post = f"{URL}/{item['id']}/post-to-chat"
    assert sent == []  # creating it sent nothing

    assert (await api.post(post, headers=marketing, json={})).status_code == 409  # no space named yet
    assert (await api.put(f"{URL}/settings", headers=marketing, json={"chat_space_name": "Staff updates"})).status_code == 403  # not an admin
    assert (await api.put(f"{URL}/settings", headers=admin, json={"chat_space_name": "Staff updates"})).status_code == 422  # no such space yet

    db_session.add(ChatSpaceRecord(id=uuid.uuid4(), name="Staff updates", webhook_sealed=seal(WEBHOOK), enabled=True))
    await db_session.commit()
    assert (await api.put(f"{URL}/settings", headers=admin, json={"chat_space_name": "staff UPDATES"})).status_code == 200
    assert (await api.get(URL, headers=marketing)).json()["chat_space_name"] == "staff UPDATES"
    assert sent == []  # saving the setting sent nothing

    done = await api.post(post, headers=marketing, json={})
    assert done.status_code == 200, done.text
    assert done.json()["space"] == "Staff updates" and done.json()["item"]["chat_posted_at"] and len(sent) == 1 and "Our launch post" in sent[0] and "/share-kit" in sent[0]
    assert WEBHOOK not in sent[0]
    assert (await api.post(post, headers=marketing, json={})).status_code == 409  # already posted
    assert (await api.post(post, headers=marketing, json={"again": True})).status_code == 200 and len(sent) == 2


async def test_chat_post_is_refused_outside_production_for_a_space_not_allowlisted(api, db_session, monkeypatch):
    sent: list[str] = []

    async def fake_post(url, body):
        sent.append(body)

    monkeypatch.setattr(google_chat, "post", fake_post)
    _, admin = await _marketer(db_session, role="admin")
    db_session.add(ChatSpaceRecord(id=uuid.uuid4(), name="Staff updates", webhook_sealed=seal(WEBHOOK), enabled=True))
    await db_session.commit()
    await api.put(f"{URL}/settings", headers=admin, json={"chat_space_name": "Staff updates"})
    item = (await api.post(URL, headers=admin, json={"piece_id": str((await _piece(db_session)).id)})).json()
    refused = await api.post(f"{URL}/{item['id']}/post-to-chat", headers=admin, json={})
    assert refused.status_code == 409 and "allowlisted" in refused.text and sent == []


def test_a_content_sequence_can_have_a_share_kit_step_that_only_makes_a_task():
    assert "share_kit" in sequence_service.S1_KINDS and sequence_service.STEP_TITLES["share_kit"]
    assert "Nothing is posted until you press it" in sequence_service.SHARE_KIT_ASK
