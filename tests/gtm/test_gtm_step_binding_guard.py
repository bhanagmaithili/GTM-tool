"""A template that would bind a stage to an agent of the wrong kind is refused at save, in plain words (the Marketing agent's Community answers trap: a 'Check' step of kind agent with no action and the agent checker-short-formats became the DRAFT agent by position). Valid templates, Blog's included, save exactly as before. Nothing is stored on a refusal."""
from __future__ import annotations

from gtm.modules.marketing_plan import step_binding
from gtm.modules.marketing_plan.channel_template import TemplateStep
from tests.gtm.test_gtm_marketing_workflows import BASE, _channel, _loaded, _person

COMMUNITY_TRAP = [{"kind": "theme_request", "label": "Pick the thread"}, {"kind": "agent", "label": "Draft", "studio_agent": "community-answer"}, {"kind": "agent", "label": "Check", "studio_agent": "checker-short-formats"},
                  {"kind": "approve", "label": "Approve"}, {"kind": "publish", "label": "Post by hand"}]  # the exact 5-step case: the Check step has no Agent action
COMMUNITY_FIXED = [COMMUNITY_TRAP[0], COMMUNITY_TRAP[1], {**COMMUNITY_TRAP[2], "kind": "review", "agent_action": "checker"}, COMMUNITY_TRAP[3], COMMUNITY_TRAP[4]]
BLOG = [{"kind": "theme_request"}, {"kind": "agent", "agent_action": "research", "studio_agent": "stub (test)"}, {"kind": "agent", "agent_action": "draft", "studio_agent": "longform"}, {"kind": "review", "agent_action": "checker", "studio_agent": "checker"},
        {"kind": "approve"}, {"kind": "publish", "agent_action": "package", "studio_agent": "framer-packager"}]
BLOG_SAVE = [{**s, "studio_agent": "stub (test)"} if s.get("studio_agent") else s for s in BLOG]  # the same shape with agents that exist as slots in a test database (the stub)


def _steps(raw):
    return [TemplateStep(**s) for s in raw]


def test_the_exact_community_trap_is_named_step_by_step_in_plain_words():
    said = step_binding.wrong_kind(_steps(COMMUNITY_TRAP))
    assert len(said) == 1 and said[0].startswith("Step 3 (Check): the agent 'checker-short-formats' is a checker agent, but this step would draft the piece")
    assert "no Agent action" in said[0] and "Set its Agent action to Checker" in said[0]


def test_valid_templates_bind_exactly_as_before_and_an_explicit_wrong_action_is_refused_too():
    assert step_binding.wrong_kind(_steps(COMMUNITY_FIXED)) == [] and step_binding.wrong_kind(_steps(BLOG)) == []
    assert step_binding.wrong_kind(_steps([{"kind": "agent", "agent_action": "draft", "studio_agent": "linkedin-packager"}]))[0].startswith("Step 1 (agent): the agent 'linkedin-packager' is a packager agent")
    assert step_binding.wrong_kind(_steps([{"kind": "agent", "studio_agent": "checker"}, {"kind": "agent", "studio_agent": "social-drafter"}]))[0].startswith("Step 1 (agent)") is True  # an earlier agent step researches: a checker there is wrong too
    assert step_binding.wrong_kind(_steps([{"kind": "agent", "enabled": False, "studio_agent": "checker"}])) == []  # a step switched off binds nothing


async def test_saving_the_trap_is_refused_and_stores_nothing_and_blog_still_saves(api, db_session):
    await _loaded(db_session)
    _, raghav = await _person(db_session, "marketing_head", grant=True)
    channel = await _channel(db_session, "Blog articles")
    url = f"{BASE}/channels/{channel.id}/template"
    before = (await api.get(url, headers=raghav)).json()
    refused = await api.put(url, json={**before["template"], "steps": COMMUNITY_TRAP}, headers=raghav)
    assert refused.status_code == 422 and "Step 3 (Check)" in refused.text and "Set its Agent action to Checker" in refused.text
    assert (await api.get(url, headers=raghav)).json()["template"]["steps"] == before["template"]["steps"]  # nothing stored
    ok = await api.put(url, json={**before["template"], "steps": BLOG_SAVE}, headers=raghav)
    assert ok.status_code == 200, ok.text
    lines = {r["stage"]: (r["label"], r["agent"], r["kind"]) for r in ok.json()["step_preflight"]}  # the line under Workflow steps: the saved steps as they bind
    assert lines["draft"] == ("Draft", "stub (test)", "stub") and lines["recheck"][1] == "stub (test)" and lines["package"][1] == "stub (test)"
