"""Re-enrich and Validate email are for admins on every screen (Rakesh, 15 Nov). A rep can still accept or skip a flagged address."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from gtm.modules.prospect_runs import re_enrich
from gtm.platform import view_as
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.sourcing_helpers import FakeStudio
from tests.gtm.test_gtm_email_check import check, setup

RE_ENRICH, VALIDATE = view_as.RE_ENRICH_ADMINS, view_as.VALIDATE_ADMINS
ONE = "11111111-1111-4111-8111-111111111111"  # fixed, not uuid4(): a random id in test names makes parallel workers collect different tests (Build, train 271)
FIELDS = {"fields": ["phone"], "try_again": False}
# Every lookup a person can press: the address, what it's sent, and what a rep is told.
LOOKUPS = [
    (f"/api/v2/sequences/{ONE}/re-enrich/plan", FIELDS, RE_ENRICH),
    (f"/api/v2/sequences/{ONE}/re-enrich", FIELDS, RE_ENRICH),
    (f"/api/v2/prospecting/prospects/{ONE}/enrichment-runs", None, RE_ENRICH),
    ("/api/v2/prospecting/prospect-enrichment-runs", {"prospect_ids": [ONE]}, RE_ENRICH),
    (f"/api/v2/email-check/contacts/{ONE}", None, VALIDATE),
    (f"/api/v2/email-check/sequences/{ONE}", None, VALIDATE),
]
# The single check has never run while viewing as someone (its own older rule, with its own words), so the admins-only rule isn't what answers there.
SWITCH_BACK = f"/api/v2/email-check/contacts/{ONE}"


def actor(role: str, viewed_by: uuid.UUID | None = None) -> Actor:
    return Actor(user_id=uuid.uuid4(), email="x@beacon.test", name="X", role=role, impersonated_by=viewed_by)


# "Admin" is the CRM's own ``is_admin``, which has always taken in the Head of Sales role as well as admin and superadmin.
@pytest.mark.parametrize(("role", "viewed", "allowed"), [("admin", False, True), ("superadmin", False, True), ("sales_head", False, True), ("ae", True, True), ("sdr", True, True), ("ae", False, False), ("sdr", False, False), ("marketing", False, False)])
def test_the_one_rule_is_an_admin_or_an_admin_viewing_as_someone(role, viewed, allowed):
    who = actor(role, uuid.uuid4() if viewed else None)
    assert view_as.admin_at_keyboard(who) is allowed
    if allowed:
        view_as.admin_only(who, RE_ENRICH)
    else:
        with pytest.raises(Forbidden, match="Only an admin can re-enrich"):
            view_as.admin_only(who, RE_ENRICH)


@pytest.mark.parametrize("role", ["ae", "sdr"])
@pytest.mark.parametrize(("url", "body", "told"), LOOKUPS)
async def test_a_rep_is_refused_on_every_lookup_in_plain_words(api, db_session, role, url, body, told):
    rep = await make_user(db_session, role=role)
    await db_session.commit()
    refused = await api.post(url, json=body, headers=bearer(token_for(rep, role)))
    assert refused.status_code == 403 and told in refused.text


@pytest.mark.parametrize(("url", "body", "told"), LOOKUPS)
async def test_an_admin_gets_past_the_rule_on_every_lookup(api, db_session, url, body, told):
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    answer = await api.post(url, json=body, headers=bearer(token_for(admin, "admin")))
    # Nothing here exists, so past the rule it's "no such thing" (or nothing queued), never "admins only".
    assert answer.status_code in (202, 404) and told not in answer.text


@pytest.mark.parametrize(("url", "body", "told"), LOOKUPS)
async def test_an_admin_viewing_as_a_rep_gets_past_the_rule_too(api, db_session, url, body, told):
    admin = await make_user(db_session, role="admin")
    rep = await make_user(db_session, role="sdr")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'view_as_write', true)"), {"u": admin})
    await db_session.commit()
    answer = await api.post(url, json=body, headers=bearer(token_for(rep, "sdr", impersonated_by=admin)))
    assert told not in answer.text
    if url == SWITCH_BACK:
        assert answer.status_code == 403 and "switch back" in answer.text
    else:
        assert answer.status_code in (202, 404)


async def test_someone_on_the_partnerships_team_who_isnt_an_admin_is_refused_there_too(api, db_session):
    partner = await make_user(db_session, role="ae", name="Pat Partner")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": partner})
    await db_session.commit()
    headers = {**bearer(token_for(partner, "ae")), "X-Workspace": "partner"}
    for url, body, told in LOOKUPS:
        refused = await api.post(url, json=body, headers=headers)
        assert refused.status_code == 403 and told in refused.text, url


async def test_a_rep_sees_what_an_admins_check_found_and_can_still_send_anyway(api, db_session):
    rep, found = await setup(db_session, email="dana@globex.com", grade="B")
    await check(db_session, FakeStudio(), rep, found, {"verdict": "unverified", "note": "No trace of them."})
    headers = bearer(token_for(rep.user_id, rep.role))
    seen = (await api.get(f"/api/v2/email-check/contacts/{found.id}", headers=headers)).json()
    assert seen["state"] == "unverified" and seen["can_send_anyway"] is True
    assert (await api.post(f"/api/v2/email-check/contacts/{found.id}", headers=headers)).status_code == 403  # They can't run one themselves.
    decided = await api.post(f"/api/v2/email-check/contacts/{found.id}/send-anyway", headers=headers)
    assert decided.status_code == 200 and decided.json()["decision"] == "send_anyway"


async def test_a_rep_can_still_skip_someone_who_moved_and_keep_or_take_an_address(api, db_session):
    rep, moved = await setup(db_session, email="dana@globex.com", grade="B")
    await check(db_session, FakeStudio(), rep, moved, {"verdict": "moved", "note": "Now at Initech."})
    headers = bearer(token_for(rep.user_id, rep.role))
    assert (await api.post(f"/api/v2/email-check/contacts/{moved.id}/skip-person", headers=headers)).status_code == 200
    _, other = await setup(db_session, email="lee@globex.com", grade="B")
    other.assigned_to_id = rep.user_id
    await db_session.flush()
    await check(db_session, FakeStudio(), rep, other, {"verdict": "different_email", "suggested_email": f"lee.{uuid.uuid4().hex[:5]}@acme.com", "email_grade": "A"})
    assert (await api.post(f"/api/v2/email-check/contacts/{other.id}/keep-old", headers=headers)).status_code == 200


async def test_the_people_tab_tells_a_rep_they_cant_re_enrich_and_an_admin_they_can(db_session):
    from tests.gtm.test_gtm_re_enrich import _campaign

    rep, sequence, _ = await _campaign(db_session)
    assert (await re_enrich.counts(db_session, rep, sequence)).can_re_enrich is False
    assert (await re_enrich.counts(db_session, actor("admin"), sequence)).can_re_enrich is True
