"""Package again: one paid Studio package run for a run whose packaging failed, on the piece that is still approved. Only the package stage re-runs, the piece is not changed, a second press is
refused, and the result lands like a first package. Studio is never called: runs are queued and finished by hand."""
from __future__ import annotations

import json

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import agent
from tests.gtm.test_gtm_content_redraft import NOW, _drafted, _studio_runs
from tests.gtm.test_gtm_content_sequence_agent import BASE, _the_run


async def _failed_package(api, db_session):
    run, piece, mine, theirs, admin, sid = await _drafted(api, db_session)
    piece_id = piece.id
    await api.post(f"/api/v2/content-pieces/{piece_id}/submit", headers=mine)  # the author sends the agent's draft for review first
    assert (await api.post(f"/api/v2/content-pieces/{piece_id}/approve", headers=theirs)).status_code == 200
    package = (await _studio_runs(db_session))[-1]
    assert package.request["stage"] == "package"
    await agent.finish(db_session, package, status="failed", output=None, error="Studio ran out of output", now=NOW.replace(hour=10))
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] == "package_failed"
    return run, piece_id, mine, theirs, admin, sid


async def test_package_again_queues_only_the_package_stage_once_and_lands_like_a_first_package(api, db_session):
    run, piece_id, mine, _, _, sid = await _failed_package(api, db_session)
    started = await api.post(f"{BASE}/runs/{run['id']}/package-again", headers=mine)
    assert started.status_code == 200 and started.json()["agent_state"] == "package_queued" and "second paid" in started.json()["agent_message"]
    again = await api.post(f"{BASE}/runs/{run['id']}/package-again", headers=mine)
    assert again.status_code == 409  # a second press queues nothing
    runs = await _studio_runs(db_session)
    assert [r.request["stage"] for r in runs] == ["draft", "package", "package"] and runs[2].request["package_again"] is True and runs[2].request["piece_id"] == str(piece_id)
    payload = await agent.build(db_session, runs[2], NOW.replace(hour=11))
    assert payload["stage"] == "package" and payload["piece"]["body"] == "The first draft."

    await agent.finish(db_session, runs[2], status="succeeded", output=json.dumps({"status": "succeeded", "package": {"variants": ["a"]}}), error=None, now=NOW.replace(hour=12))
    assert (await _the_run(api, mine, sid))["agent_state"] == "packaged"
    piece = await db_session.get(ContentPieceRecord, piece_id)
    assert piece.status == "approved" and piece.body == "The first draft."  # the approved piece is untouched


async def test_package_again_that_fails_again_is_package_failed_and_can_be_tried_once_more(api, db_session):
    run, _, mine, _, _, sid = await _failed_package(api, db_session)
    assert (await api.post(f"{BASE}/runs/{run['id']}/package-again", headers=mine)).status_code == 200
    second = (await _studio_runs(db_session))[-1]
    await agent.finish(db_session, second, status="failed", output=None, error="out of tokens", now=NOW.replace(hour=12))
    assert (await _the_run(api, mine, sid))["agent_state"] == "package_failed"
    assert (await api.post(f"{BASE}/runs/{run['id']}/package-again", headers=mine)).status_code == 200


async def test_package_again_is_refused_unless_packaging_failed(api, db_session):
    run, _, mine, _, _, _ = await _drafted(api, db_session)
    refused = await api.post(f"{BASE}/runs/{run['id']}/package-again", headers=mine)  # drafted, never packaged
    assert refused.status_code == 409 and "packaging failed" in refused.text
    assert len(await _studio_runs(db_session)) == 1


async def test_package_again_is_for_the_owner_creator_or_an_admin_only(api, db_session):
    run, _, mine, theirs, admin, _ = await _failed_package(api, db_session)
    assert (await api.post(f"{BASE}/runs/{run['id']}/package-again", headers=theirs)).status_code == 403
    assert len(await _studio_runs(db_session)) == 2
    assert (await api.post(f"{BASE}/runs/{run['id']}/package-again", headers=admin)).status_code == 200


def test_a_failed_package_says_the_publishers_own_words_when_they_are_inside_the_package():
    from gtm.modules.content_sequences import pipeline

    assert pipeline.package_reasons({"package": "blocked: the asset is not approved"}) == "blocked: the asset is not approved"
    said = pipeline.package_reasons({"package": {"status": "blocked", "reason": "no approver", "open_questions": ["payload_spec?", {"question": "utm_rules?"}]}})
    assert said == "no approver; package blocked; payload_spec?; utm_rules?"
    assert pipeline.package_reasons({"package": {"payload": {}}}) == "" and pipeline.package_reasons(None) == ""


async def test_a_partial_package_shows_the_reason_that_was_inside_the_package_field(api, db_session):
    run, _, mine, _, _, sid = await _failed_package(api, db_session)
    assert (await api.post(f"{BASE}/runs/{run['id']}/package-again", headers=mine)).status_code == 200
    again = (await _studio_runs(db_session))[-1]
    out = json.dumps({"status": "partial", "package": "blocked: the asset is not approved", "errors": []})
    await agent.finish(db_session, again, status="succeeded", output=out, error=None, now=NOW.replace(hour=12))
    shown = await _the_run(api, mine, sid)
    assert shown["agent_state"] == "package_failed" and "partly finished" in shown["agent_message"] and "blocked: the asset is not approved" in shown["agent_message"]
