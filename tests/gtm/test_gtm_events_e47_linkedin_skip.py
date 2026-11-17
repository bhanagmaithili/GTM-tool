"""E47-4: a LinkedIn step whose own "only if" is false is skipped (the sequence goes on) in Marketing sequences only. Pure logic: no clock, nothing sent."""

from __future__ import annotations

from types import SimpleNamespace

from gtm.modules.sequences.conditions import own_condition_false


def step(kind="linkedin", condition="has_linkedin"):
    return SimpleNamespace(kind=kind, condition=condition)


def test_a_false_only_if_on_a_marketing_linkedin_step_skips_it():
    sequence, nobody = SimpleNamespace(workspace="marketing"), SimpleNamespace(linkedin_url=None, phone=None, linkedin_status=None)
    assert own_condition_false(step(), sequence, nobody) is True


def test_a_true_only_if_or_no_condition_does_not_skip():
    sequence = SimpleNamespace(workspace="marketing")
    found = SimpleNamespace(linkedin_url="https://linkedin.com/in/pat", phone=None, linkedin_status=None)
    assert own_condition_false(step(), sequence, found) is False
    assert own_condition_false(step(condition=None), sequence, SimpleNamespace(linkedin_url=None, phone=None, linkedin_status=None)) is False


def test_other_workspaces_and_other_step_kinds_are_left_as_they_were():
    nobody = SimpleNamespace(linkedin_url=None, phone=None, linkedin_status=None)
    for workspace in ("sales", "partner"):
        assert own_condition_false(step(), SimpleNamespace(workspace=workspace), nobody) is False
    assert own_condition_false(step(kind="call", condition="has_phone"), SimpleNamespace(workspace="marketing"), nobody) is False
    assert own_condition_false(step(), None, nobody) is False and own_condition_false(step(), SimpleNamespace(workspace="marketing"), None) is False
