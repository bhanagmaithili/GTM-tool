"""The publish step, P1: the website sections an admin allows, the details form, the allowed moves between states, and the leaks. Nothing talks to Studio or the website."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from gtm.modules.content import publish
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
        publish.move(piece, "preview_ready")  # nothing skips the preview request
    with pytest.raises(Conflict):
        publish.move(piece, "live")
    publish.move(piece, "publishing")
    publish.move(piece, "preview_ready")
    with pytest.raises(Conflict):
        publish.move(piece, "promoting")  # no deployment id yet: there is nothing to put live
    piece.deployment_id = "dep_1"
    publish.move(piece, "promoting")
    publish.move(piece, "live")
    for state in ("publishing", "promoting", "failed", "none"):
        with pytest.raises(Conflict):
            publish.move(piece, state)  # live is the end


def test_a_failure_can_be_retried_but_a_promote_retry_needs_its_deployment():
    piece = _piece()
    publish.move(piece, "publishing")
    publish.move(piece, "failed")
    with pytest.raises(Conflict):
        publish.move(piece, "promoting")
    publish.move(piece, "publishing")
    assert piece.publish_state == "publishing"


def test_only_the_approver_or_an_admin_may_promote_never_the_author_and_only_after_a_preview():
    class Who:
        def __init__(self, user_id, is_admin=False):
            self.user_id, self.is_admin = user_id, is_admin

    author, approver, other = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    piece = _piece(author_id=author, approver_id=approver)
    assert not publish.may_promote(Who(approver), piece)  # no preview yet
    piece.publish_state = "preview_ready"
    assert publish.may_promote(Who(approver), piece) and publish.may_promote(Who(other, True), piece) and publish.may_promote(Who(author, True), piece)
    assert not publish.may_promote(Who(author), piece) and not publish.may_promote(Who(other), piece)
    same = _piece(author_id=author, approver_id=author, publish_state="preview_ready")
    assert not publish.may_promote(Who(author), same)  # the author is never enough
    piece.status = "posted"
    assert not publish.may_promote(Who(approver), piece)


def test_the_payload_is_the_approved_text_only_and_a_promote_carries_the_deployment_and_the_body_again():
    piece = _piece(publish_meta_title="Implementation automation", publish_meta_description="What it is.", publish_target="Pillar pages", publish_key="k1", deployment_id="dep_1", preview_url="https://p.example.com")
    preview, promote = publish.payload(piece, "preview"), publish.payload(piece, "promote")
    assert preview["slug"] == "what-is-implementation-automation" and preview["body"] == "The approved text." and "deployment_id" not in preview
    assert (promote["deployment_id"], promote["preview_url"], promote["body"], promote["idempotency_key"]) == ("dep_1", "https://p.example.com", "The approved text.", "k1")
    assert not {"account", "account_id", "account_name", "customer", "facts", "token", "secret", "key"} & (set(preview) | set(promote))


async def _admin(db_session):
    admin = await make_user(db_session, role="admin")
    return admin, {**bearer(token_for(admin, "admin")), **MARKETING}


async def test_an_admin_keeps_the_short_list_of_website_sections_and_it_starts_empty(api, db_session):
    _, admin = await _admin(db_session)
    _, mine, *_ = (await _approved(api, db_session))[1:]
    assert (await api.get(f"{BASE}/publish-targets", headers=admin)).json() == {"targets": []}
    assert (await api.put(f"{BASE}/publish-targets", headers=mine, json={"targets": ["Blog"]})).status_code == 403
    assert (await api.put(f"{BASE}/publish-targets", headers=admin, json={"targets": ["Blog", "blog"]})).status_code == 422
    saved = (await api.put(f"{BASE}/publish-targets", headers=admin, json={"targets": ["Pillar pages", " Blog "]})).json()
    assert saved["targets"] == ["Pillar pages", "Blog"]
    assert (await api.get(f"{BASE}/publish-targets", headers=mine)).json()["targets"] == ["Pillar pages", "Blog"]


async def test_the_details_form_fills_in_the_address_meta_texts_and_section_and_says_what_is_missing(api, db_session):
    _, admin = await _admin(db_session)
    await api.put(f"{BASE}/publish-targets", headers=admin, json={"targets": ["Pillar pages"]})
    pid, _, mine, _, theirs = await _approved(api, db_session, kind="page")
    await api.post(f"{BASE}/{pid}/approve", headers=theirs)
    block = (await api.get(f"{BASE}/{pid}", headers=mine)).json()["publish"]
    assert (block["state"], block["slug"], block["can_edit_details"], block["can_promote"], block["targets"]) == ("none", "encore-launch-post", True, False, ["Pillar pages"])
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
            assert (await api.put(f"{BASE}/publish-targets", headers=headers, json={"targets": ["Blog"]})).status_code == 403
            assert (await api.patch(f"{BASE}/{pid}/publish-details", headers=headers, json={"meta_title": "x"})).status_code == 403
