"""The 'owner works in' tag is worked out from facts, and the facts are checked against the real app, so a release that adds or removes a page cannot leave the tag stale."""
from __future__ import annotations

from pathlib import Path

from fastapi.routing import iter_route_contexts

from gtm.app import create_app
from gtm.modules.marketing_plan import vocabulary, works_in_facts

ROOT = Path(__file__).resolve().parents[2]


def test_every_place_an_owner_can_work_in_has_facts_and_a_status():
    assert set(works_in_facts.FACTS) == set(vocabulary.WORKS_IN), "a place was added to or removed from WORKS_IN: update works_in_facts.FACTS to match (and its page)"
    assert set(vocabulary.WORKS_IN_STATUS) == set(vocabulary.WORKS_IN) and set(vocabulary.WORKS_IN_STATUS.values()) <= set(vocabulary.WORKS_IN_STATUS_LABELS)
    assert all(f for f in works_in_facts.FACTS.values())


def test_every_fact_is_real_the_module_imports_the_route_is_mounted_and_the_page_file_is_there():
    paths = {r.path for r in iter_route_contexts(create_app().routes)}
    for key, facts in works_in_facts.FACTS.items():
        for f in facts:
            assert works_in_facts._present(f.module), f"{key}: module {f.module} is gone ({f.what})"  # noqa: SLF001
            assert any(p == f.route or p.startswith(f.route + "/") for p in paths), f"{key}: route {f.route} is not mounted ({f.what})"
            assert (ROOT / f.frontend).exists(), f"{key}: page {f.frontend} is gone ({f.what})"


def test_the_status_follows_the_modules_all_there_is_exists_some_is_partly_none_needs_build(monkeypatch):
    assert set(vocabulary.WORKS_IN_STATUS.values()) == {"exists"}  # every place the plan names is built today (evidence in works_in_facts)
    gone = {"gtm.modules.outreach"}
    monkeypatch.setattr(works_in_facts, "_present", lambda m: m not in gone)
    assert works_in_facts.status_of("email_sequences") == "partly" and works_in_facts.status_of("my_day") == "exists"
    monkeypatch.setattr(works_in_facts, "_present", lambda m: False)
    assert works_in_facts.status_of("my_day") == "needs_build" and works_in_facts.status_of("nonsense") is None
