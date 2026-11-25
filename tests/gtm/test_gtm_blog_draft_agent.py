"""The Blog articles draft ran the SOCIAL drafter (prod, 24 Nov): its template has three agent steps with no Agent action (Research, Draft = long-form, Social Sharing = social drafter), and the position rule gave the draft to the
last one. A 150-word social post, hashtags and demo link included, came back as the blog. Now a template with two or more drafting agents and no action gives the draft to the FIRST drafter; the later one has no stage of its own.
Every other template reads exactly as before (the 14 production channels are in test_gtm_agent_binding_table)."""
from __future__ import annotations

from gtm.modules.content_sequences import agent_binding
from gtm.modules.marketing_plan import step_binding
from gtm.modules.marketing_plan.channel_template import ChannelTemplate, TemplateStep


def blog(**changes) -> ChannelTemplate:
    """The Blog articles template as it was saved in prod on 24 Nov."""
    steps = [
        TemplateStep(kind="agent", label="Research", studio_agent="research"),
        TemplateStep(kind="theme_request", label="Topic and brief"),
        TemplateStep(kind="agent", label="Draft", studio_agent="longform"),
        TemplateStep(kind="review", label="Author review", agent_action="checker", studio_agent="checker"),
        TemplateStep(kind="approve", label="Approval"),
        TemplateStep(kind="publish", label="Publish", agent_action="package", studio_agent="framer-packager"),
        TemplateStep(kind="agent", label="Social Sharing", studio_agent="social-drafter"),
    ]
    return ChannelTemplate(steps=[s.model_copy(update=changes.get(s.label, {})) for s in steps])


def test_the_blog_draft_goes_to_the_long_form_drafter_not_the_social_one():
    template = blog()
    assert agent_binding.actions_of(list(template.steps)) == ["research", None, "draft", "checker", None, "package", "none"]
    assert [agent_binding.stage_name(template, stage) for stage in agent_binding.STAGES] == ["research", "longform", "checker", "framer-packager"]
    assert {r["stage"]: r["agent"] for r in agent_binding.preflight(template)} == {"research": "research", "draft": "longform", "recheck": "checker", "package": "framer-packager"}


def test_the_draft_stage_still_finds_its_agent_when_the_run_names_the_wrong_step_label():
    """A run's own steps carry no agent names, so by position they still call the last agent step the draft: its label ("Social Sharing") must not pick the social agent."""
    assert agent_binding.stage_name(blog(), "draft", "Social Sharing") == "longform" and agent_binding.stage_name(blog(), "draft", "Draft") == "longform"


def test_two_drafters_and_no_research_step_still_gives_the_draft_to_the_first():
    template = ChannelTemplate(steps=[TemplateStep(kind="agent", label="Draft", studio_agent="longform"), TemplateStep(kind="agent", label="Social Sharing", studio_agent="social-drafter")])
    assert agent_binding.actions_of(list(template.steps)) == ["draft", "none"] and agent_binding.stage_name(template, "draft") == "longform"


def test_an_explicit_agent_action_always_wins_and_the_old_position_rule_stays_for_everything_else():
    explicit = blog(Draft={"agent_action": "draft"})
    assert agent_binding.stage_name(explicit, "draft") == "longform"
    plain_two = ChannelTemplate(steps=[TemplateStep(kind="agent", label="Research", studio_agent="research"), TemplateStep(kind="agent", label="Draft", studio_agent="casestudy")])
    assert agent_binding.actions_of(list(plain_two.steps)) == ["research", "draft"]
    unnamed = ChannelTemplate(steps=[TemplateStep(kind="agent", label="A"), TemplateStep(kind="agent", label="B"), TemplateStep(kind="agent", label="C")])
    assert agent_binding.actions_of(list(unnamed.steps)) == ["research", "research", "draft"]  # no names to read: the last drafts, as before
    stubbed = ChannelTemplate(steps=[TemplateStep(kind="agent", label="Research", studio_agent="stub (test)"), TemplateStep(kind="agent", label="Draft", studio_agent="stub (test)"), TemplateStep(kind="agent", label="More", studio_agent="stub (test)")])
    assert agent_binding.actions_of(list(stubbed.steps)) == ["research", "research", "draft"]  # the all-stub channel is untouched
    one_drafter = ChannelTemplate(steps=[TemplateStep(kind="agent", label="Research", studio_agent="research"), TemplateStep(kind="agent", label="Find", studio_agent="research"), TemplateStep(kind="agent", label="Draft", studio_agent="community-answer")])
    assert agent_binding.actions_of(list(one_drafter.steps)) == ["research", "research", "draft"]


def test_a_template_with_a_step_that_would_not_run_says_so_in_plain_words_and_others_say_nothing():
    notes = step_binding.unclear(list(blog().steps))
    assert len(notes) == 1 and notes[0].startswith("Step 7 (Social Sharing): the agent 'social-drafter' drafts too, but an earlier step drafts first") and "Agent action" in notes[0]
    assert step_binding.unclear(list(blog(**{"Social Sharing": {"agent_action": "none"}}).steps)) == []  # it says what it does: nothing to note
    assert step_binding.unclear(list(blog(Draft={"agent_action": "draft"}).steps)) == []
