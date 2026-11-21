"""The agent mode switch: Test (stub) or Live agents per channel, admin only; Live is refused with the reason unless every agent has a ready Studio slot and the spend cap is above 0. Nothing is called or started."""
from __future__ import annotations

from gtm.modules.marketing_plan import agent_defaults
from gtm.modules.sourcing.models import StudioJobSlotRecord
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_workflows import BASE, _channel, _loaded

LONG = ["research", "longform", "checker", "framer-packager"]


async def _ready_template(api, ceo, owner, channel):
    url = f"{BASE}/channels/{channel.id}/template"
    view = (await api.get(url, headers=ceo)).json()
    body = {"owner_id": str(owner), "approver_ids": [str(owner)], "persona": "CTOs", "motion": "M1 Enterprise", "steps": view["defaults"]["steps"]}
    assert (await api.put(url, json=body, headers=ceo)).status_code == 200
    return url


async def _slots(db_session, names, enabled=True):
    for n in names:
        db_session.add(StudioJobSlotRecord(key=f"{agent_defaults.SLOT_PREFIX}{n}", kind="agent", studio_id=f"studio-{n}", enabled=enabled))
    await db_session.flush()


async def test_live_is_refused_until_every_agent_has_a_ready_slot_and_the_cap_is_above_zero_then_fills_the_agents_and_test_puts_the_stub_back(api, db_session):
    await _loaded(db_session)
    owner, ceo = await _person(db_session, "ceo")
    _, harika = await _person(db_session, "marketing")
    channel = await _channel(db_session, "Blog articles")
    url = await _ready_template(api, ceo, owner, channel)
    mode = f"{url}/agent-mode"
    assert (await api.put(mode, json={"mode": "live"}, headers=harika)).status_code == 403  # admins only
    first = await api.put(mode, json={"mode": "live"}, headers=ceo)
    assert first.status_code == 422 and "not set up" in first.text and "longform" in first.text  # no slots
    assert (await api.get(url, headers=ceo)).json()["template"]["agent_mode"] == "test"  # nothing changed
    await _slots(db_session, LONG[:3])  # one agent still missing (the Framer packager)
    assert "framer-packager" in (await api.put(mode, json={"mode": "live"}, headers=ceo)).text
    await _slots(db_session, LONG[3:])
    capped = await api.put(mode, json={"mode": "live"}, headers=ceo)
    assert capped.status_code == 422 and "spend cap" in capped.text  # every slot is ready but the cap is 0
    assert (await api.put(f"{BASE}/spend-cap", json={"cap_usd": 5}, headers=ceo)).status_code == 200
    await db_session.refresh(channel)
    channel.setup = {**channel.setup, "template_approval": {"status": "approved", "by": str(owner), "at": "2026-11-22T00:00:00", "changed_since": False}}  # signed off before the mode change
    await db_session.flush()
    live = (await api.put(mode, json={"mode": "live"}, headers=ceo)).json()
    steps = {s["label"]: s for s in live["template"]["steps"]}
    assert live["template"]["agent_mode"] == "live"
    assert steps["Research"]["studio_agent"] == "research" and steps["Draft"]["studio_agent"] == "longform"
    assert steps["Author review"]["studio_agent"] == "checker" and steps["Author review"]["agent_action"] == "checker"
    assert steps["Publish"]["studio_agent"] == "framer-packager" and steps["Publish"]["agent_action"] == "package"
    assert live["approval"]["status"] == "not_approved" and live["approval"]["changed_since"] is True  # a mode change re-opens approval
    assert {o["value"]: o["selectable"] for o in live["options"]["agents"]}["longform"] is True
    again = (await api.put(url, json={**live["template"], "agent_mode": "test"}, headers=ceo)).json()
    assert again["template"]["agent_mode"] == "live"  # a plain save never changes the mode
    test = (await api.put(mode, json={"mode": "test"}, headers=ceo)).json()
    steps = {s["label"]: s for s in test["template"]["steps"]}
    assert test["template"]["agent_mode"] == "test" and steps["Research"]["studio_agent"] == "stub (test)" and steps["Draft"]["studio_agent"] == "stub (test)"
    assert steps["Author review"]["studio_agent"] is None and steps["Publish"]["studio_agent"] is None and steps["Publish"]["agent_action"] is None


async def test_the_defaults_by_channel_type_and_what_has_no_switch(api, db_session):
    assert agent_defaults.names_of(agent_defaults.BY_CHANNEL["Employee share kit"]) == ["social-drafter", "checker-short-formats", "internal-chat-packager"]
    assert agent_defaults.names_of(agent_defaults.BY_CHANNEL["Newsletter"]) == ["email-drafter", "checker-short-formats", "brevo-packager"]
    assert agent_defaults.names_of(agent_defaults.BY_CHANNEL["YouTube"]) == ["script-drafter", "checker-short-formats"]
    assert agent_defaults.names_of(agent_defaults.BY_CHANNEL["Reddit and communities"]) == ["research", "community-answer", "checker-short-formats"]
    await _loaded(db_session)
    owner, ceo = await _person(db_session, "ceo")
    roi = await _channel(db_session, "ROI calculator")
    refused = await api.put(f"{BASE}/channels/{roi.id}/template/agent-mode", json={"mode": "test"}, headers=ceo)
    assert refused.status_code == 422 and "no agent steps" in refused.text  # a project has no agents and no switch
    blog = await _channel(db_session, "Blog articles")
    unsaved = await api.put(f"{BASE}/channels/{blog.id}/template/agent-mode", json={"mode": "test"}, headers=ceo)
    assert unsaved.status_code == 422 and "Save the people and steps first" in unsaved.text
    other = await _channel(db_session, "AI answers")
    assert (await api.put(f"{BASE}/channels/{other.id}/template/agent-mode", json={"mode": "live"}, headers=ceo)).status_code in (422, 404)
    view = (await api.get(f"{BASE}/channels/{blog.id}/template", headers=ceo)).json()
    agents = {o["value"]: o for o in view["options"]["agents"]}
    assert agents["stub (test)"]["selectable"] is True and agents["longform"]["selectable"] is False and agents["longform"]["reason"] == "Slot not set up"
