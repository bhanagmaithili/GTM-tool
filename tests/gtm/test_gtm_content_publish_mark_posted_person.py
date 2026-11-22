"""Mark as posted on the Publish screen (new flow): decided per piece, not by the Publish page's named-people list. The person on THIS piece's Publish step and the channel's owner may mark it posted;
a marketing person on another piece is refused WITH words; an admin is unchanged. Records only: nothing is posted anywhere."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import text

from gtm.modules.content import bell
from gtm.modules.content_plan import flag
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from gtm.modules.marketing_plan import seed
from gtm.modules.marketing_plan.channel_template import ChannelTemplate, stored
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_plan_research import switch_flow

M = {workspace.HEADER: "marketing"}
ADDRESS = "https://youtu.be/test-video"


async def _marketer(session, name):
    user = await make_user(session, role="marketing")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:i, 'marketing_workspace', true)"), {"i": user})
    return user, {**bearer(token_for(user, "marketing")), **M}


async def _piece(api, session, maker, owner):
    await seed.apply(session, dry_run=False)
    channel = await switch_flow(session, "YouTube", True)
    channel.setup = {**(channel.setup or {}), "template": stored(ChannelTemplate(owner_id=owner, persona="Head of Implementation", motion="M2 - mid-market, Tier 1", piece_kind="video", rhythm="weekly", steps=[{"kind": "agent"}]))}
    admin = await make_user(session, role="admin")
    for cap in ("marketing_workspace", "marketing_admin"):
        await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:i, :c, true)"), {"i": admin, "c": cap})
    await session.commit()
    ah = {**bearer(token_for(admin, "admin")), **M}
    made = (await api.post("/api/v2/content-pieces", headers=ah, json={"title": "TEST encore video", "kind": "video", "body": "Script", "channel": "YouTube", "approver_id": str(await make_user(session, role="marketing_head"))})).json()
    pid = uuid.UUID(made["id"])
    await session.execute(text("UPDATE content_pieces SET status = 'approved', approved_at = now() WHERE id = :i"), {"i": pid})
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key=flag.norm("YouTube"), period_start=date(2026, 12, 7), publish_on=date(2026, 12, 7), slot_state="triggered", piece_id=pid)
    session.add(run)
    await session.flush()
    session.add(RunStep(id=uuid.uuid4(), run_id=run.id, position=0, enabled=True, kind="publish", label="Make it live", user_id=maker, offset_days=2))
    await session.commit()
    return pid, ah


async def test_the_publish_step_person_who_is_also_the_channel_owner_marks_a_youtube_test_piece_posted_and_the_alert_clears(api, db_session, monkeypatch):
    harika, hh = await _marketer(db_session, "Harika")
    pid, _ = await _piece(api, db_session, harika, harika)
    cleared = []

    async def spy(session, piece):
        cleared.append(piece.id)

    monkeypatch.setattr(bell, "clear_make_live", spy)
    done = await api.post(f"/api/v2/content-publish/{pid}/mark-posted", headers=hh, json={"url": ADDRESS})
    assert done.status_code == 200, done.text
    assert (done.json()["status"], done.json()["posted_url"]) == ("posted", ADDRESS) and cleared == [pid]


async def test_the_channel_owner_who_is_not_on_the_publish_step_may_also_mark_it(api, db_session):
    owner, oh = await _marketer(db_session, "owner")
    maker, _ = await _marketer(db_session, "maker")
    pid, _ = await _piece(api, db_session, maker, owner)
    assert (await api.post(f"/api/v2/content-publish/{pid}/mark-posted", headers=oh, json={"url": ADDRESS})).status_code == 200


async def test_a_marketing_person_not_named_on_the_piece_is_refused_with_words_and_nothing_changes(api, db_session):
    harika, _ = await _marketer(db_session, "Harika")
    _, other = await _marketer(db_session, "other")
    pid, ah = await _piece(api, db_session, harika, harika)
    refused = await api.post(f"/api/v2/content-publish/{pid}/mark-posted", headers=other, json={"url": ADDRESS})
    assert refused.status_code == 403 and "Publish step" in refused.text and "mark it as posted" in refused.text
    assert (await api.get(f"/api/v2/content-pieces/{pid}", headers=ah)).json()["status"] == "approved"


async def test_an_admin_still_marks_it_posted(api, db_session):
    harika, _ = await _marketer(db_session, "Harika")
    pid, ah = await _piece(api, db_session, harika, harika)
    done = await api.post(f"/api/v2/content-publish/{pid}/mark-posted", headers=ah, json={"url": ADDRESS})
    assert done.status_code == 200 and done.json()["status"] == "posted"
