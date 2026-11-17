"""X-6 (c): a video is ONE piece with TWO approval stages: the script first, then, after the author attaches the final file, the second set of steps."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES, SETTINGS = "/api/v2/content-pieces", "/api/v2/content-pieces/settings"
APPLY = f"{SETTINGS}/suggested-chains/apply"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


def _video(raghav, harika=None):
    return [{"label": "Script approval", "approver_id": str(raghav), "stage": 1}, {"label": "File approval", "approver_id": str(raghav), "stage": 2}]


async def test_a_video_goes_back_to_its_author_after_stage_one_and_through_stage_two_after_it_is_sent_again(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    saved = await api.put(SETTINGS, headers=admin, json={"chains": {"video": _video(raghav)}})
    assert saved.status_code == 200 and [s["stage"] for s in saved.json()["chains"]["video"]] == [1, 2]
    pid = (await api.post(PIECES, headers=mine, json={"title": "Demo video", "kind": "video", "body": "Script."})).json()["id"]
    sent = (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).json()
    assert sent["status"] == "in_review" and sent["stage"] == 1 and [c["label"] for c in sent["chain"]] == ["Script approval"]

    after = (await api.post(f"{PIECES}/{pid}/approve", headers=raghav_h)).json()
    assert after["status"] == "draft" and after["stage"] == 2 and after["chain"] == [] and after["owner"]["id"] == after["author"]["id"]
    assert after["posted_url"] is None and "stage_approved" in [e["kind"] for e in after["events"]]
    assert (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["can_edit"] is True  # the author (not the approver who answered) attaches the final file

    await api.patch(f"{PIECES}/{pid}", headers=mine, json={"link": "https://drive.example/final.mp4"})
    second = (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).json()
    assert second["status"] == "in_review" and second["stage"] == 2 and [c["label"] for c in second["chain"]] == ["File approval"]
    done = (await api.post(f"{PIECES}/{pid}/approve", headers=raghav_h)).json()
    assert done["status"] == "approved" and done["stage"] == 2


async def test_a_send_back_in_stage_two_stays_in_stage_two(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    await api.put(SETTINGS, headers=admin, json={"chains": {"video": _video(raghav)}})
    pid = (await api.post(PIECES, headers=mine, json={"title": "Demo video", "kind": "video", "body": "Script."})).json()["id"]
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    await api.post(f"{PIECES}/{pid}/approve", headers=raghav_h)
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    back = (await api.post(f"{PIECES}/{pid}/send-back", headers=raghav_h, json={"body": "Fix the audio."})).json()
    assert back["status"] == "sent_back" and back["stage"] == 2
    again = (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).json()
    assert again["stage"] == 2 and [c["label"] for c in again["chain"]] == ["File approval"]


async def test_a_kind_without_stage_two_steps_has_one_stage_as_before(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    await api.put(SETTINGS, headers=admin, json={"chains": {"post": [{"label": "Approve", "approver_id": str(raghav)}]}})
    pid = (await api.post(PIECES, headers=mine, json={"title": "Post", "kind": "post", "body": "x"})).json()["id"]
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    done = (await api.post(f"{PIECES}/{pid}/approve", headers=raghav_h)).json()
    assert done["status"] == "approved" and done["stage"] == 1


async def test_the_suggested_video_chain_has_both_stages_and_the_stage_is_checked(api, db_session):
    _, admin = await _admin(db_session)
    seo, _ = await _marketer(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    await api.post(APPLY, headers=admin, json={"seo": str(seo), "head": str(head)})
    video = (await api.get(SETTINGS, headers=admin)).json()["chains"]["video"]
    assert [(s["label"], s["stage"]) for s in video] == [("Script check", 1), ("Script approval", 1), ("File check", 2), ("Final approval", 2)]
    bad = await api.put(SETTINGS, headers=admin, json={"chains": {"video": [{"label": "X", "approver_id": str(head), "stage": 3}]}})
    assert bad.status_code == 422
