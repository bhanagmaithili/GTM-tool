"""Content sequences: a sequence whose Draft step has an agent can't be approved without a motion (M1 to M5) and a persona; the approver, who may not edit the sequence, says them as they approve; a sequence nobody's agent drafts approves as before; the people who may not use Marketing get 403."""
from __future__ import annotations

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_agent import BASE
from tests.gtm.test_gtm_content_sequences import STEPS, _marketer, _sequence

AGENT_STEPS = [{"kind": "theme_request", "offset_days": 0}, {"kind": "agent", "label": "Draft the article", "agent": "pipeline", "offset_days": 1}, {"kind": "review", "offset_days": 2}, {"kind": "publish", "offset_days": 3}]


async def _waiting(api, db_session, steps=AGENT_STEPS, **extra):
    _, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    sid = (await _sequence(api, mine, approver, **extra))["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=steps)
    assert (await api.post(f"{BASE}/{sid}/submit", headers=mine)).json()["status"] == "awaiting_approval"
    return sid, mine, theirs


async def test_an_agent_sequence_without_a_motion_and_persona_cannot_be_approved_and_says_what_to_set(api, db_session):
    sid, _, theirs = await _waiting(api, db_session)
    refused = await api.post(f"{BASE}/{sid}/approve", headers=theirs)
    assert refused.status_code == 422
    assert "Set a motion" in refused.text and "Set a persona" in refused.text
    assert (await api.get(f"{BASE}/{sid}", headers=theirs)).json()["status"] == "awaiting_approval"  # nothing was approved or half-saved
    only_motion = await api.post(f"{BASE}/{sid}/approve", headers=theirs, json={"motion": "M3 SI partners"})
    assert only_motion.status_code == 422 and "Set a persona" in only_motion.text and "Set a motion" not in only_motion.text
    assert (await api.post(f"{BASE}/{sid}/approve", headers=theirs, json={"motion": "A - not a sales motion", "persona": "SI alliance lead"})).status_code == 422  # a letter is not an M-number


async def test_the_approver_sets_the_motion_and_persona_as_they_approve_and_it_is_approved_not_sent_back(api, db_session):
    sid, mine, theirs = await _waiting(api, db_session)
    assert (await api.patch(f"{BASE}/{sid}", headers=theirs, json={"motion": "M3 SI partners"})).status_code == 403  # the approver may not edit it, so approving is where they say it
    done = await api.post(f"{BASE}/{sid}/approve", headers=theirs, json={"motion": " M3 SI partners ", "persona": " SI alliance lead "})
    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["status"], body["motion"], body["persona"]) == ("approved", "M3 SI partners", "SI alliance lead")
    assert (await api.get(f"{BASE}/{sid}", headers=mine)).json()["motion"] == "M3 SI partners"


async def test_a_motion_and_persona_already_on_the_sequence_are_enough_and_a_call_without_a_body_works_as_before(api, db_session):
    sid, _, theirs = await _waiting(api, db_session, persona="Head of Implementation", motion="M2 - mid-market")
    assert (await api.post(f"{BASE}/{sid}/approve", headers=theirs)).json()["status"] == "approved"


async def test_a_second_approver_stage_keeps_what_the_first_approver_said(api, db_session):
    _, mine = await _marketer(db_session)
    first, theirs = await _marketer(db_session, "marketing_head")
    second, others = await _marketer(db_session, "marketing_head")
    sid = (await _sequence(api, mine, first, second_approver_id=str(second)))["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=AGENT_STEPS)
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    stage = (await api.post(f"{BASE}/{sid}/approve", headers=theirs, json={"motion": "M1 Enterprise", "persona": "VP Engineering"})).json()
    assert (stage["status"], stage["approval_stage"], stage["motion"]) == ("awaiting_approval", 1, "M1 Enterprise")
    assert (await api.post(f"{BASE}/{sid}/approve", headers=others)).json()["status"] == "approved"  # the second one needs nothing more


async def test_a_sequence_no_agent_drafts_still_approves_without_either(api, db_session):
    sid, _, theirs = await _waiting(api, db_session, steps=STEPS)
    done = await api.post(f"{BASE}/{sid}/approve", headers=theirs)
    assert done.status_code == 200 and done.json()["status"] == "approved"


async def test_nobody_outside_marketing_can_approve_with_a_motion_in_any_workspace(api, db_session):
    sid, _, _ = await _waiting(api, db_session)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            call = await api.post(f"{BASE}/{sid}/approve", headers=headers, json={"motion": "M1 Enterprise", "persona": "x"})
            assert call.status_code == 403, (role, headers.get(workspace.HEADER), call.status_code)
