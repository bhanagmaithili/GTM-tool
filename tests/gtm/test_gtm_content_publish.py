"""The publish step (staged flow): the website sections an admin allows (each with its collection), the details form, the allowed moves between states (none, publishing, staged, live, failed, edited, removed; no Promote), how a Studio answer is applied, Refresh status, and the leaks. Nothing talks to Studio or the website."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from gtm.modules.content import publish, publish_flow
from gtm.modules.content.models import ContentPieceRecord
from gtm.platform import workspace
from gtm.platform.errors import Conflict
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_posting import MARKETING, _approved

BASE = "/api/v2/content-pieces"


def _piece(**kw) -> ContentPieceRecord:
    return ContentPieceRecord(**{"id": uuid.uuid4(), "kind": "page", "title": "What is implementation automation?", "body": "The approved text.", "status": "approved", "publish_state": "none", **kw})


def test_the_state_only_moves_along_the_allowed_edges():
    piece = _piece()
    with pytest.raises(Conflict):
        publish.move(piece, "staged")  # nothing skips the request to the website
    with pytest.raises(Conflict):
        publish.move(piece, "live")
    publish.move(piece, "publishing")
    with pytest.raises(Conflict):
        publish.move(piece, "live")  # nothing skips the staging copy
    publish.move(piece, "staged")
    publish.move(piece, "publishing")  # sending again = a fresh staging copy
    publish.move(piece, "staged")
    publish.move(piece, "edited")  # the check found the staged copy changed: a flag, not the end
    publish.move(piece, "staged")  # ... and sees it staged again after a fix
    publish.move(piece, "removed")
    publish.move(piece, "publishing")  # a removed copy can be sent again
    publish.move(piece, "staged")
    publish.move(piece, "live")
    for state in ("publishing", "staged", "failed", "none", "edited", "removed"):
        with pytest.raises(Conflict):
            publish.move(piece, state)  # live is the end


def test_a_failure_can_be_retried_and_there_is_no_promote_state():
    piece = _piece()
    publish.move(piece, "publishing")
    publish.move(piece, "failed")
    with pytest.raises(Conflict):
        publish.move(piece, "live")
    publish.move(piece, "publishing")
    assert piece.publish_state == "publishing"
    assert "promoting" not in publish.EDGES and "preview_ready" not in publish.EDGES and not hasattr(publish, "may_promote")


def test_the_payload_is_the_approved_text_only_and_a_status_check_carries_no_text():
    piece = _piece(publish_meta_title="Implementation automation", publish_meta_description="What it is.", publish_target="Pillar pages", publish_key="k1")
    stage, status = publish.payload(piece, "publish", "Pillar pages CMS"), publish.payload(piece, "status")
    assert stage["slug"] == "what-is-implementation-automation" and stage["body"] == "The approved text." and stage["idempotency_key"] == "k1" and stage["stage"] == "publish" and stage["collection"] == "Pillar pages CMS"
    assert status == {"piece_id": str(piece.id), "stage": "status", "idempotency_key": "k1"}
    piece.framer_item_id = "item-9"
    assert publish.payload(piece, "status")["framer_item_id"] == "item-9" and publish.payload(piece, "publish")["framer_item_id"] == "item-9"  # sending again updates the same website item
    assert not {"account", "account_id", "account_name", "customer", "facts", "token", "secret", "key", "deployment_id", "preview_url"} & (set(stage) | set(status))


async def _approved_page(api, db_session):
    pid, _, mine, _, theirs = await _approved(api, db_session, kind="page")
    await api.post(f"{BASE}/{pid}/approve", headers=theirs)
    row = (await db_session.scalars(select(ContentPieceRecord).where(ContentPieceRecord.id == uuid.UUID(pid)))).one()
    return pid, mine, theirs, row


async def test_a_studio_answer_is_applied_once_stale_keys_are_ignored_and_live_runs_mark_as_posted(api, db_session):
    pid, mine, _, row = await _approved_page(api, db_session)
    row.publish_state, row.publish_key = "publishing", "k1"
    await db_session.commit()
    assert not await publish_flow.apply_result(db_session, row, {"idempotency_key": "old", "stage": "publish", "status": "staged", "staging_url": "https://s.example.com/x"})  # a stale answer is ignored
    assert row.publish_state == "publishing"
    staged = {"idempotency_key": "k1", "stage": "publish", "status": "staged", "staging_url": "https://s.example.com/x", "framer_item_id": "item-1"}
    assert await publish_flow.apply_result(db_session, row, staged) and row.publish_state == "staged" and row.staging_url == "https://s.example.com/x" and row.framer_item_id == "item-1"
    assert not await publish_flow.apply_result(db_session, row, staged)  # the same answer twice changes nothing
    with pytest.raises(Conflict):
        await publish_flow.apply_result(db_session, row, {"idempotency_key": "k1", "stage": "status", "status": "promoted"})
    live = {"idempotency_key": "k1", "stage": "status", "status": "live", "live_url": "https://www.example.com/what-is-it"}
    assert await publish_flow.apply_result(db_session, row, live)
    await db_session.commit()
    assert not await publish_flow.apply_result(db_session, row, live)
    detail = (await api.get(f"{BASE}/{pid}", headers=mine)).json()
    assert (detail["status"], detail["posted_url"], detail["publish"]["state"], detail["publish"]["live_url"]) == ("posted", "https://www.example.com/what-is-it", "live", "https://www.example.com/what-is-it")
    kinds = [e["kind"] for e in detail["events"]]
    assert "posted" in kinds and kinds.count("tracked_link") == 1  # A3-3: going live also notes the tracked link, once


async def test_a_failed_answer_keeps_a_plain_note_and_the_piece_can_be_sent_again(api, db_session):
    _, _, _, row = await _approved_page(api, db_session)
    row.publish_state, row.publish_key = "publishing", "k2"
    await db_session.commit()
    assert await publish_flow.apply_result(db_session, row, {"idempotency_key": "k2", "stage": "publish", "status": "failed", "error": "Framer was not reachable."})
    assert (row.publish_state, row.publish_note) == ("failed", "Framer was not reachable.")
    publish.move(row, "publishing")


async def test_refresh_status_only_exists_for_a_staged_piece_and_is_inert_until_the_website_check_is_connected(api, db_session):
    pid, mine, _, row = await _approved_page(api, db_session)
    url = f"{BASE}/{pid}/publish-refresh"
    assert (await api.post(url, headers=mine)).status_code == 409  # nothing staged
    row.publish_state = "staged"
    await db_session.commit()
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]["can_refresh"] is True
    refused = await api.post(url, headers=mine)
    assert refused.status_code == 409 and "isn't connected" in refused.text


async def _admin(db_session):
    admin = await make_user(db_session, role="admin")
    return admin, {**bearer(token_for(admin, "admin")), **MARKETING}


async def test_an_admin_keeps_the_short_list_of_website_sections_and_it_starts_empty(api, db_session):
    _, admin = await _admin(db_session)
    _, mine, *_ = (await _approved(api, db_session))[1:]
    assert (await api.get(f"{BASE}/publish-targets", headers=admin)).json() == {"targets": []}
    assert (await api.put(f"{BASE}/publish-targets", headers=mine, json={"targets": [{"name": "Blog"}]})).status_code == 403
    assert (await api.put(f"{BASE}/publish-targets", headers=admin, json={"targets": [{"name": "Blog"}, {"name": "blog"}]})).status_code == 422
    saved = (await api.put(f"{BASE}/publish-targets", headers=admin, json={"targets": [{"name": "Pillar pages", "collection": "Pillars"}, {"name": " Blog "}]})).json()
    expected = [{"name": "Pillar pages", "collection": "Pillars"}, {"name": "Blog", "collection": ""}]
    assert saved["targets"] == expected  # each section carries the website collection its pieces go to
    assert (await api.get(f"{BASE}/publish-targets", headers=mine)).json()["targets"] == expected


async def test_the_details_form_fills_in_the_address_meta_texts_and_section_and_says_what_is_missing(api, db_session):
    _, admin = await _admin(db_session)
    await api.put(f"{BASE}/publish-targets", headers=admin, json={"targets": [{"name": "Pillar pages", "collection": "Pillars"}]})
    pid, _, mine, _, theirs = await _approved(api, db_session, kind="page")
    await api.post(f"{BASE}/{pid}/approve", headers=theirs)
    block = (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]
    assert (block["state"], block["slug"], block["can_edit_details"], block["can_refresh"], block["targets"]) == ("none", "encore-launch-post", True, False, ["Pillar pages"])
    assert block["missing"] == ["a meta title", "a meta description", "the website section"]
    url = f"{BASE}/{pid}/publish-details"
    assert (await api.patch(url, headers=theirs, json={"meta_title": "x"})).status_code == 403  # the approver does not fill in the author's form
    assert (await api.patch(url, headers=mine, json={"target": "Somewhere else"})).status_code == 422
    assert (await api.patch(url, headers=mine, json={"slug": "!!!"})).status_code == 422
    done = (await api.patch(url, headers=mine, json={"slug": "What Is It?", "meta_title": "Meta", "meta_description": "Desc", "target": " Pillar pages "})).json()["publish"]
    assert (done["slug"], done["meta_title"], done["target"], done["missing"]) == ("what-is-it", "Meta", "Pillar pages", [])
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["events"][-1]["kind"] == "publish_details"


async def test_details_are_closed_once_it_is_with_the_website_and_other_kinds_have_no_publish_section(api, db_session):
    pid, _, mine, _, theirs = await _approved(api, db_session, kind="page")
    await api.post(f"{BASE}/{pid}/approve", headers=theirs)
    row = (await db_session.scalars(select(ContentPieceRecord).where(ContentPieceRecord.id == uuid.UUID(pid)))).one()
    row.publish_state = "publishing"
    await db_session.commit()
    assert (await api.patch(f"{BASE}/{pid}/publish-details", headers=mine, json={"meta_title": "late"})).status_code == 409
    assert (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]["can_edit_details"] is False
    post_id, _, post_mine, *_ = await _approved(api, db_session, kind="post")
    assert (await api.get(f"{BASE}/{post_id}", headers=post_mine)).json()["publish"] is None
    assert (await api.patch(f"{BASE}/{post_id}/publish-details", headers=post_mine, json={"meta_title": "x"})).status_code == 422


async def test_nobody_outside_marketing_reaches_the_publish_endpoints_in_any_workspace(api, db_session):
    pid, _, mine, *_ = await _approved(api, db_session, kind="page")
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.get(f"{BASE}/publish-targets", headers=headers)).status_code == 403
            assert (await api.put(f"{BASE}/publish-targets", headers=headers, json={"targets": [{"name": "Blog"}]})).status_code == 403
            assert (await api.patch(f"{BASE}/{pid}/publish-details", headers=headers, json={"meta_title": "x"})).status_code == 403
            assert (await api.post(f"{BASE}/{pid}/publish-refresh", headers=headers)).status_code == 403
            assert (await api.post(f"{BASE}/publish-refresh", headers=headers)).status_code == 403
