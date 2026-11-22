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
    _, raghav = await _person(db_session, "marketing_head", grant=True)  # a marketing admin by name, not the CEO
    gate = await api.put(mode, json={"mode": "live"}, headers=raghav)
    assert gate.status_code == 403 and "Only the CEO plugs in live agents" in gate.text  # live is the CEO's own gate, like switching a channel on
    assert (await api.put(mode, json={"mode": "test"}, headers=raghav)).status_code == 200  # test stays a marketing admin's
    bare = {**(await api.get(url, headers=ceo)).json()["template"], "motion": None}
    await api.put(url, json=bare, headers=ceo)  # no sales motion chosen
    nomotion = await api.put(mode, json={"mode": "live"}, headers=ceo)
    assert nomotion.status_code == 422 and "sales motion" in nomotion.text and (await api.get(url, headers=ceo)).json()["template"]["agent_mode"] == "test"
    await api.put(url, json={**bare, "motion": "M1 Enterprise"}, headers=ceo)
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
    rows = lambda v: [(r["stage"], r["agent"], r["kind"]) for r in v["agent_preflight"]]  # noqa: E731 - the read-only preflight, made by the binding's own code
    want = [("research", "research", "real"), ("draft", "longform", "real"), ("recheck", "checker", "real"), ("package", "framer-packager", "real")]
    assert rows((await api.get(url, headers=ceo)).json()) == want  # Live: what runs now
    assert {o["value"]: o["selectable"] for o in live["options"]["agents"]}["longform"] is True  # offered from the CRM slots, labelled in Title Case
    again = (await api.put(url, json={**live["template"], "agent_mode": "test"}, headers=ceo)).json()
    assert again["template"]["agent_mode"] == "live"  # a plain save never changes the mode
    test = (await api.put(mode, json={"mode": "test"}, headers=ceo)).json()
    steps = {s["label"]: s for s in test["template"]["steps"]}
    assert test["template"]["agent_mode"] == "test" and steps["Research"]["studio_agent"] == "stub (test)" and steps["Draft"]["studio_agent"] == "stub (test)"
    assert steps["Author review"]["studio_agent"] is None and steps["Publish"]["studio_agent"] is None and steps["Publish"]["agent_action"] is None
    assert rows(test) == want  # Test: what Live WOULD run, shown before pressing Live


async def test_the_agents_are_the_crm_slots_and_the_defaults_are_an_admin_setting_that_live_reads(api, db_session):
    await _loaded(db_session)
    owner, ceo = await _person(db_session, "ceo")
    _, harika = await _person(db_session, "marketing")
    base = f"{BASE}/agent-defaults"
    assert (await api.get(base, headers=harika)).status_code == 403
    view = (await api.get(base, headers=ceo)).json()
    rows = {c["channel"]: c for c in view["channels"]}
    assert rows["Blog articles"]["roles"] == {"research": "research", "draft": "longform", "checker": "checker", "package": "framer-packager"} and rows["Blog articles"]["overridden"] is False  # the seed
    assert rows["Newsletter"]["roles"]["draft"] == "email-drafter" and rows["Employee share kit"]["roles"]["package"] == "internal-chat-packager"
    assert rows["Reddit and communities"]["roles"] == {"research": None, "draft": "community-answer", "checker": "checker-short-formats", "package": None}
    assert "ROI calculator" not in rows and all(c["type_key"] != "project" for c in view["channels"])  # a project has no agents
    assert [a["value"] for a in view["agents"]] == ["stub (test)"]  # no slots yet: only the stub
    await _slots(db_session, ["longform", "social-drafter"])
    db_session.add(StudioJobSlotRecord(key=f"{agent_defaults.SLOT_PREFIX}old-agent", kind="agent", studio_id="x", enabled=False))
    await db_session.flush()
    agents = {a["value"]: a for a in (await api.get(base, headers=ceo)).json()["agents"]}
    assert set(agents) == {"stub (test)", "longform", "social-drafter"}  # a disabled slot is not offered
    assert agents["social-drafter"]["label"] == "Social Drafter" and agents["longform"]["selectable"] is True
    bad = await api.put(f"{base}/Blog articles", json={"draft": "old-agent"}, headers=ceo)
    assert bad.status_code == 422 and "not enabled Studio slots" in bad.text
    assert (await api.put(f"{base}/ROI calculator", json={"draft": "longform"}, headers=ceo)).status_code == 422
    saved = (await api.put(f"{base}/Blog articles", json={"draft": "social-drafter"}, headers=ceo)).json()
    blog = next(c for c in saved["channels"] if c["channel"] == "Blog articles")
    assert blog["roles"] == {"research": None, "draft": "social-drafter", "checker": None, "package": None} and blog["overridden"] is True
    channel = await _channel(db_session, "Blog articles")
    url = await _ready_template(api, ceo, owner, channel)
    await _slots(db_session, [])  # nothing more
    assert (await api.put(f"{url}/agent-mode", json={"mode": "live"}, headers=ceo)).status_code == 422  # the spend cap is still 0
    await api.put(f"{BASE}/spend-cap", json={"cap_usd": 5}, headers=ceo)
    live = (await api.put(f"{url}/agent-mode", json={"mode": "live"}, headers=ceo)).json()
    steps = {s["label"]: s for s in live["template"]["steps"]}
    assert steps["Draft"]["studio_agent"] == "social-drafter" and steps["Research"]["studio_agent"] is None and steps["Publish"]["studio_agent"] is None  # Live reads the setting
    unknown = {**live["template"], "steps": [{**live["template"]["steps"][0], "studio_agent": "made-up"}, *live["template"]["steps"][1:]]}
    refused = await api.put(url, json=unknown, headers=ceo)
    assert refused.status_code == 422 and "made-up" in refused.text  # a name that is not a slot is refused at save time
    reset = (await api.delete(base, headers=ceo)).json()
    assert next(c for c in reset["channels"] if c["channel"] == "Blog articles")["roles"]["draft"] == "longform"
    roi = await _channel(db_session, "ROI calculator")
    refused = await api.put(f"{BASE}/channels/{roi.id}/template/agent-mode", json={"mode": "test"}, headers=ceo)
    assert refused.status_code == 422 and "no agent steps" in refused.text  # a project has no agents and no switch
    blog2 = await _channel(db_session, "Prebuilt demo videos")
    unsaved = await api.put(f"{BASE}/channels/{blog2.id}/template/agent-mode", json={"mode": "test"}, headers=ceo)
    assert unsaved.status_code == 422 and "Save the people and steps first" in unsaved.text


async def test_the_real_plan_names_find_their_agents_and_research_stays_the_test_agent(db_session):
    from gtm.modules.marketing_plan import agent_defaults as ad

    await _loaded(db_session)
    real = ["Benchmark report", "Blog articles", "Case studies", "Community answers", "Comparison pages (5 new)", "Employee share kit", "LinkedIn company page", "LinkedIn founder and leader posts", "Newsletter", "Pillar Pages", "Prebuilt demo videos", "Reddit and communities", "ROI calculator", "YouTube"]  # Data's export of the 14 real channel names
    plans = {name: await ad.plan_for(db_session, name) for name in real}
    assert plans["Comparison pages (5 new)"].draft == "longform" and plans["LinkedIn founder and leader posts"].draft == "social-drafter" and plans["Pillar Pages"].draft == "longform"  # these three found nothing before
    assert plans["Benchmark report"] is None and plans["ROI calculator"] is None  # projects have no live agents
    assert all(p is not None for n, p in plans.items() if n not in ("Benchmark report", "ROI calculator")) and plans['Blog articles'].research == 'research' and plans['Community answers'].research is None  # the long-form channels name the v2 Research agent; Find threads stays the test agent


async def test_the_preflight_shows_a_stage_left_to_a_person_by_design_as_by_hand_not_refused(db_session):
    from gtm.modules.marketing_plan import agent_preflight
    from gtm.modules.marketing_plan.channel_template import ChannelTemplate, TemplateStep

    await _loaded(db_session)
    steps = [TemplateStep(kind="agent", label="Draft", agent_action="draft"), TemplateStep(kind="review", label="Review"), TemplateStep(kind="publish", label="Publish")]
    for name in ("Community answers", "Reddit and communities", "YouTube", "Prebuilt demo videos"):
        rows = {r.stage: r for r in await agent_preflight.rows(db_session, name, ChannelTemplate(steps=steps))}
        assert rows["package"].kind == "by_hand" and rows["package"].agent is None, name  # plan package None: posted by hand
        assert rows["draft"].kind == "real", name
    refused = {r.stage: r.kind for r in await agent_preflight.rows(db_session, "Blog articles", ChannelTemplate(steps=[TemplateStep(kind="agent", label="Draft", agent_action="draft", studio_agent="longform"), TemplateStep(kind="publish", label="Publish")], agent_mode="live"))}
    assert refused["package"] == "none"  # a real channel whose step names no agent stays 'refused'


async def test_the_brevo_sender_is_saved_and_read_back_by_admins_only_and_the_packager_reads_it(api, db_session):
    from gtm.modules.marketing_plan import brevo_sender

    await _loaded(db_session)
    _, ceo = await _person(db_session, "ceo")
    _, harika = await _person(db_session, "marketing")
    url = f"{BASE}/brevo-sender"
    assert (await api.get(url, headers=harika)).status_code == 403 and (await api.put(url, headers=harika, json={"name": "Beacon", "email": "news@beacon.li"})).status_code == 403  # not a non-admin's
    assert (await api.get(url, headers=ceo)).json() == {"name": "", "email": "", "set": False}  # nothing set yet
    assert (await api.put(url, headers=ceo, json={"name": "  ", "email": "news@beacon.li"})).status_code == 422
    assert (await api.put(url, headers=ceo, json={"name": "Beacon", "email": "not-an-email"})).status_code == 422
    saved = await api.put(url, headers=ceo, json={"name": "  Beacon   News ", "email": " news@beacon.li "})
    assert saved.status_code == 200 and saved.json() == {"name": "Beacon News", "email": "news@beacon.li", "set": True}
    assert (await api.get(url, headers=ceo)).json()["email"] == "news@beacon.li"
    from gtm.modules.sourcing.settings import load

    assert ((await load(db_session)).event_sweeps or {})[brevo_sender.KEY] == {"name": "Beacon News", "email": "news@beacon.li"}  # the key the Brevo packager's input reads (content_brevo_sender)
