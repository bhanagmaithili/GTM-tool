"""Writing guidelines (item 5): a house style and a per-channel guideline in the Marketing settings blob. Editors (house style: admins and the people an admin lists; a channel: its owner, a Marketing head, an admin), who/when stamps,
the cap, nobody outside Marketing, and the keys on the Studio requests only while the switch is ON (house_style, channel_guidelines, guidelines_note); approved facts and claims keep their keys."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select, text

from gtm.modules.content_sequences import agent, pipeline, runner
from gtm.modules.marketing_backlog import guidelines, intel
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequence_agent import _on, _setup, _slots
from tests.gtm.test_gtm_marketing_backlog import MARKETING, URL, make_channel, marketer
from tests.gtm.test_gtm_marketing_backlog_intel import _slot

HOUSE = f"{URL}/guidelines/house-style"
SETTINGS = f"{URL}/guidelines-settings"
NOW = datetime(2026, 11, 18, 9)


async def _admin(session):
    admin = await make_user(session, role="admin")
    return admin, {**bearer(token_for(admin, "admin")), **MARKETING}


async def test_the_house_style_is_edited_by_admins_and_the_people_an_admin_lists_and_read_by_the_team(api, db_session):
    _, admin = await _admin(db_session)
    writer, theirs = await marketer(db_session)
    _, reader = await marketer(db_session)
    await db_session.commit()
    assert (await api.put(HOUSE, headers=theirs, json={"text": "Plain, short."})).status_code == 403  # not on the list yet
    assert (await api.get(HOUSE, headers=reader)).json()["can_edit"] is False
    listed = await api.put(SETTINGS, headers=admin, json={"house_editor_ids": [str(writer)]})
    assert listed.status_code == 200 and len(listed.json()["house_editor_names"]) == 1
    done = await api.put(HOUSE, headers=theirs, json={"text": "  Plain, short.  "})
    assert done.status_code == 200 and done.json()["text"] == "Plain, short." and done.json()["can_edit"] is True
    seen = (await api.get(HOUSE, headers=reader)).json()
    assert seen["text"] == "Plain, short." and seen["edited_by"] and seen["edited_at"] and seen["can_edit"] is False  # everyone on the team reads it, with who and when
    assert (await api.put(HOUSE, headers=admin, json={"text": "Admins edit too"})).status_code == 200


async def test_a_channel_guideline_is_edited_by_its_owner_a_head_or_an_admin_and_by_nobody_else(api, db_session):
    owner, mine = await marketer(db_session)
    _, other = await marketer(db_session)
    _, head = await marketer(db_session, "marketing_head")
    _, admin = await _admin(db_session)
    channel = await make_channel(db_session, owner=owner)
    await db_session.commit()
    url = f"{URL}/channels/{channel.id}/guidelines"
    assert (await api.put(url, headers=other, json={"text": "Mine now"})).status_code == 403  # a colleague who is not the owner reads only
    assert (await api.get(url, headers=other)).json()["can_edit"] is False
    done = await api.put(url, headers=mine, json={"text": "Lead with the answer."})
    assert done.status_code == 200 and done.json()["can_edit"] is True
    read = (await api.get(url, headers=other)).json()
    assert (read["text"], read["can_edit"]) == ("Lead with the answer.", False) and read["edited_by"] and read["edited_at"]
    assert (await api.put(url, headers=head, json={"text": "Head edit"})).status_code == 200 and (await api.put(url, headers=admin, json={"text": "Admin edit"})).status_code == 200
    assert (await api.put(url, headers=mine, json={"text": "x" * (guidelines.MAX_CHARS + 1)})).status_code == 422  # one size cap


async def test_viewing_as_the_owner_gives_the_owners_edit_right_and_nobody_outside_marketing_gets_in(api, db_session):
    owner, _ = await marketer(db_session)
    admin_id, _ = await _admin(db_session)
    channel = await make_channel(db_session, owner=owner)
    await db_session.commit()
    url = f"{URL}/channels/{channel.id}/guidelines"
    as_owner = {**bearer(token_for(owner, "marketing", impersonated_by=admin_id)), **MARKETING}
    assert (await api.put(url, headers=as_owner, json={"text": "Not allowed"})).status_code == 403  # viewing as without edit rights stays read-only
    assert (await api.get(url, headers=as_owner)).json()["can_edit"] is True  # but the screen already shows the owner's own right
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'view_as_write', true)"), {"u": admin_id})
    await db_session.commit()
    assert (await api.put(url, headers=as_owner, json={"text": "Written while viewing as the owner"})).status_code == 200  # with edit rights the viewed user is the actor
    for role in ("ae", "sdr", "partnerships", "viewer"):
        who = await make_user(db_session, role=role)
        headers = {**bearer(token_for(who, role)), **MARKETING}
        await db_session.commit()
        assert [(await api.get(HOUSE, headers=headers)).status_code, (await api.put(HOUSE, headers=headers, json={"text": "x"})).status_code, (await api.get(url, headers=headers)).status_code,
                (await api.put(url, headers=headers, json={"text": "x"})).status_code, (await api.get(SETTINGS, headers=headers)).status_code, (await api.put(SETTINGS, headers=headers, json={"on": True})).status_code] == [403] * 6
    _, plain = await marketer(db_session)
    await db_session.commit()
    assert (await api.get(SETTINGS, headers=plain)).status_code == 403 and (await api.put(SETTINGS, headers=plain, json={"on": True})).status_code == 403  # the switch and the editors list are the admin's


async def test_the_request_to_studio_carries_the_guidelines_only_while_the_switch_is_on_and_only_what_is_written(api, db_session):
    owner, mine = await marketer(db_session)
    _, admin = await _admin(db_session)
    channel = await make_channel(db_session, owner=owner, name="Pillar Pages")
    await _slot(db_session)
    await db_session.commit()
    assert (await api.put(HOUSE, headers=admin, json={"text": "Short sentences. No hype."})).status_code == 200
    assert (await api.put(f"{URL}/channels/{channel.id}/guidelines", headers=mine, json={"text": "Open with the answer."})).status_code == 200
    ask = lambda: pipeline.payload(db_session, None, asset_type="page", channel="Pillar pages (5)", program=None, theme="x")  # noqa: E731  (the sequence's old text, the plan channel renamed since)
    keys = ("house_style", "channel_guidelines", "guidelines_note")
    off = await ask()
    assert not any(k in off for k in keys)  # written but switched off: nothing is sent
    assert (await api.put(SETTINGS, headers=admin, json={"on": True})).json()["on"] is True
    on = await ask()
    assert (on["house_style"], on["channel_guidelines"]) == ("Short sentences. No hype.", "Open with the answer.") and "hard limits" in on["guidelines_note"]
    assert {"approved_facts", "client_permissions", "competitor_claims", "source_library"} <= set(on)  # the facts and claims keep their place
    assert (await api.put(f"{URL}/channels/{channel.id}/guidelines", headers=mine, json={"text": ""})).status_code == 200
    only_house = await ask()
    assert "house_style" in only_house and "channel_guidelines" not in only_house  # empty text is left out, never sent blank
    assert (await api.put(HOUSE, headers=admin, json={"text": ""})).status_code == 200
    blank = await ask()
    assert not any(k in blank for k in keys)  # nothing written: no keys at all
    assert (await api.put(HOUSE, headers=admin, json={"text": "Back again"})).status_code == 200
    run = await intel.queue_for(db_session, channel, owner, NOW)
    await db_session.commit()
    asked = await intel.build(db_session, run, NOW)
    assert asked["house_style"] == "Back again" and "channel_guidelines" not in asked  # the idea slot is told too


async def test_the_sequence_agent_call_carries_the_guidelines_of_its_channel_when_on(api, db_session):
    steps = [{"kind": "agent", "offset_days": 0, "agent": "sequence_run"}]
    sid, _, mine, _, admin = await _setup(api, db_session, steps)
    channel = await make_channel(db_session, name="LinkedIn company page")
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    assert studio.job_slot == agent.AGENT_SLOT and sid
    first = await agent.build(db_session, studio, NOW)
    assert not any(k in first for k in ("house_style", "channel_guidelines"))  # off
    await guidelines.set_on(db_session, True)
    await guidelines._save(db_session, {**await guidelines._blob(db_session), "house_style": {"text": "House words"}, "channels": {str(channel.id): {"text": "Channel words"}}})
    await db_session.commit()
    on = await agent.build(db_session, studio, NOW)
    assert (on["house_style"], on["channel_guidelines"], on["max_drafts"]) == ("House words", "Channel words", 5) and on["nothing_is_sent"] is True
