"""Gate G10 in the publish flow: the claims and website audits answer assured, blocked or unchecked about a staged page.
An empty list is not 'assured'; only `blocked` stops 'ready to go live'; `unchecked` is shown and stops nothing; the module absent or failing is `unchecked`, never an error."""
from __future__ import annotations

import importlib
import types

import pytest

from gtm.modules.content import publish_audit

pytestmark = pytest.mark.asyncio
PIECE = types.SimpleNamespace(staging_url="https://s.example.com/x", live_url=None, asset_id=None)


def _modules(monkeypatch, found):
    real = importlib.import_module
    monkeypatch.setattr(importlib, "import_module", lambda name: found if name == publish_audit.FINDINGS and found is not None else (_raise(name) if name == publish_audit.FINDINGS else real(name)))


def _raise(name):
    raise ImportError(name)


async def test_the_gate_is_assured_blocked_or_unchecked_and_never_raises(monkeypatch):
    seen = {}
    answer = {"status": "assured", "reason": "Checked recently, nothing serious open.", "findings": []}

    async def gate(session, *, urls=(), asset_ids=()):
        seen["asked"] = (list(urls), list(asset_ids))
        if isinstance(answer, Exception):
            raise answer
        return answer

    _modules(monkeypatch, types.SimpleNamespace(gate=gate))
    assert await publish_audit.gate(None, PIECE) == ("assured", "Checked recently, nothing serious open.", []) and seen["asked"] == (["https://s.example.com/x"], [])  # no note on the panel
    answer = {"status": "blocked", "reason": "1 serious finding(s) open.", "findings": [{"title": "A claim has no source"}, types.SimpleNamespace(summary="The page is slow")]}
    got = await publish_audit.gate(None, PIECE)
    assert (got.status, got.blockers) == ("blocked", ["A claim has no source", "The page is slow"])
    answer = {"status": "unchecked", "reason": "The claims audit has not run lately.", "findings": []}
    got = await publish_audit.gate(None, PIECE)
    assert (got.status, got.blockers, got.reason) == ("unchecked", [], "The claims audit has not run lately.")  # shown as 'Not yet checked', blocks nothing
    answer = {"status": "something-new", "reason": "", "findings": []}
    assert (await publish_audit.gate(None, PIECE)).status == "unchecked"  # a status we do not know is never assured
    answer = {"status": "blocked", "reason": "", "findings": []}
    assert (await publish_audit.gate(None, PIECE)).blockers  # blocked always says something
    answer = RuntimeError("down")
    assert (await publish_audit.gate(None, PIECE)).status == "unchecked" and await publish_audit.blockers(None, PIECE) == []  # a failure never raises or blocks


async def test_the_module_absent_or_an_older_build_is_unchecked_unless_it_finds_something(monkeypatch):
    _modules(monkeypatch, None)
    assert (await publish_audit.gate(None, PIECE)).status == "unchecked" and await publish_audit.blockers(None, PIECE) == []  # the module is not on this build
    found = []

    async def open_blocking_findings(session, *, urls=(), asset_ids=()):
        return found

    _modules(monkeypatch, types.SimpleNamespace(open_blocking_findings=open_blocking_findings))
    assert (await publish_audit.gate(None, PIECE)).status == "unchecked"  # an empty list proves nothing: not 'assured'
    found.append({"text": "A claim has no source"})
    got = await publish_audit.gate(None, PIECE)
    assert (got.status, got.blockers) == ("blocked", ["A claim has no source"])
