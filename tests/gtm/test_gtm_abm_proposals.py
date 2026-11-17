"""Propose Tier 1 changes (C25-1): suggestions are kept once, change no tier until approved, the first forty are an admin's to approve, a declined one stays quiet,
and the Studio answer reaches them through the audit callback."""
from __future__ import annotations

import json

from sqlalchemy import text

from gtm.integrations.studio import AgentAccess
from gtm.modules.marketing_abm import proposals, service
from gtm.modules.marketing_plan import audits_callback, audits_run
from tests.gtm.test_gtm_marketing_control import MARKETING
from tests.gtm.factories import bearer, make_account, make_user, token_for

URL = "/api/v2/marketing/abm"


TOKEN = {"Authorization": "Bearer service-1"}


async def _who(db_session, role):
    user = await make_user(db_session, role=role)
    if role == "ceo":  # the Control panel needs the Marketing workspace, as in test_gtm_marketing_control._person
        await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
        await db_session.commit()
    return token_for(user, role)


async def _tier_of(db_session, account_id):
    return (await db_session.execute(text("SELECT abm_tier FROM companies WHERE id = :a"), {"a": account_id})).scalar()


async def _run(db_session, answer):
    run = (await db_session.execute(text("INSERT INTO mp_audit_run (id, audit_id, status) SELECT gen_random_uuid(), id, 'running' FROM mp_audit WHERE key = 'tier1_propose' RETURNING id"))).scalar()
    await db_session.commit()
    return run


async def test_suggestions_are_kept_once_change_no_tier_and_a_declined_one_stays_quiet(api, db_session):
    admin = await _who(db_session, "ceo")  # the CEO approves by role
    new = await make_account(db_session, name="Nova Corp", domain="novacorp.com")
    old = await make_account(db_session, name="Old Co", domain="oldco.com", abm_tier="tier_1")
    await api.post("/api/v2/marketing/control/audits/load", headers={**bearer(admin), **MARKETING})
    run = await _run(db_session, None)
    rows = {"proposals": [
        {"account": "Nova Corp", "domain": "novacorp.com", "action": "replace", "replaces": "Old Co", "reason": "Two meetings this month"},
        {"account": "Nobody Inc", "action": "add", "reason": "Fits"},
        {"account": "Bad", "action": "swap", "reason": "x"},
        {"account": "Nova Corp", "domain": "novacorp.com", "action": "replace", "replaces": "Old Co", "reason": "Two meetings this month"},
    ]}
    assert await proposals.take_in(db_session, run, rows) == (2, 2)  # a repeat and an unknown action are skipped
    await db_session.commit()
    listed = (await api.get(f"{URL}/proposals", headers=bearer(admin))).json()
    assert {r["account_name"] for r in listed["rows"]} == {"Nova Corp", "Nobody Inc"}
    assert await _tier_of(db_session, new) is None  # nothing has changed a tier
    nova = next(r for r in listed["rows"] if r["account_name"] == "Nova Corp")
    nobody = next(r for r in listed["rows"] if r["account_name"] == "Nobody Inc")
    assert nova["replaces_name"] == "Old Co" and nobody["company_id"] is None
    assert (await api.post(f"{URL}/proposals/{nobody['id']}/decision", json={"approve": True}, headers=bearer(admin))).status_code == 422  # no account matches
    assert (await api.post(f"{URL}/proposals/{nobody['id']}/decision", json={"approve": False}, headers=bearer(admin))).json()["status"] == "declined"
    assert await proposals.take_in(db_session, run, {"proposals": [{"account": "Nobody Inc", "action": "add", "reason": "Fits"}]}) == (0, 1)  # declined, same reason: quiet
    assert await proposals.take_in(db_session, run, {"proposals": [{"account": "Nobody Inc", "action": "add", "reason": "Now has a deal"}]}) == (1, 0)  # a changed reason is heard
    await db_session.commit()


async def test_approving_a_replacement_moves_the_tier_with_the_reason_logged_and_only_the_right_people_decide(api, db_session, monkeypatch):
    ceo, admin, mkt = await _who(db_session, "ceo"), await _who(db_session, "admin"), await _who(db_session, "marketing")
    john = await make_user(db_session, role="sales_head")  # an admin role, but not the owner: approval is the permission, granted by name, and the first forty are the owner's
    head = token_for(john, "sales_head")
    new = await make_account(db_session, name="Nova Corp", domain="novacorp.com")
    old = await make_account(db_session, name="Old Co", domain="oldco.com")
    await api.put(f"{URL}/{old}/tier", json={"tier": "tier_1", "reason": "On the forty"}, headers=bearer(ceo))
    await api.post("/api/v2/marketing/control/audits/load", headers={**bearer(admin), **MARKETING})
    run = await _run(db_session, None)
    await proposals.take_in(db_session, run, {"proposals": [{"account": "Nova Corp", "domain": "novacorp.com", "action": "replace", "replaces": "Old Co", "reason": "Two meetings"}]})
    await db_session.commit()
    row = (await api.get(f"{URL}/proposals", headers=bearer(mkt))).json()["rows"][0]
    listed = (await api.get(f"{URL}/proposals", headers=bearer(head))).json()
    assert listed["can_decide"] is False and listed["tier1_count"] == 1  # nobody is named, and fewer than forty are Tier 1
    for who in (mkt, head, admin):  # a marketing person, John without a grant, an admin without a grant
        assert (await api.post(f"{URL}/proposals/{row['id']}/decision", json={"approve": True}, headers=bearer(who))).status_code == 403
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'tier1_approve', true)"), {"u": john})
    await db_session.commit()
    assert (await api.post(f"{URL}/proposals/{row['id']}/decision", json={"approve": True}, headers=bearer(head))).status_code == 403  # named, even an admin role, but the first forty are the owner's
    monkeypatch.setattr(service, "FIRST_LIST", 1)  # the first list is complete: the named person decides, whatever their role
    done = await api.post(f"{URL}/proposals/{row['id']}/decision", json={"approve": True}, headers=bearer(head))
    assert done.status_code == 200 and done.json()["status"] == "approved"
    assert await _tier_of(db_session, new) == "tier_1" and await _tier_of(db_session, old) is None
    log = (await db_session.execute(text("SELECT reason FROM abm_tier_log WHERE kind = 'tier' AND company_id = :a ORDER BY at"), {"a": new})).scalars().all()
    assert log and "Two meetings" in log[-1]
    assert (await api.post(f"{URL}/proposals/{row['id']}/decision", json={"approve": False}, headers=bearer(ceo))).status_code == 409  # decided once


async def test_the_ceo_approves_by_role_while_the_list_is_short(api, db_session):
    ceo, mkt = await _who(db_session, "ceo"), await _who(db_session, "marketing")
    account = await make_account(db_session, name="Nova Corp", domain="novacorp.com")
    await api.post("/api/v2/marketing/control/audits/load", headers={**bearer(ceo), **MARKETING})
    run = await _run(db_session, None)
    await proposals.take_in(db_session, run, {"proposals": [{"account": "Nova Corp", "domain": "novacorp.com", "action": "add", "reason": "Two meetings"}]})
    await db_session.commit()
    row = (await api.get(f"{URL}/proposals", headers=bearer(ceo))).json()["rows"][0]
    assert (await api.get(f"{URL}/proposals", headers=bearer(ceo))).json()["can_decide"] is True
    assert (await api.post(f"{URL}/proposals/{row['id']}/decision", json={"approve": True}, headers=bearer(ceo))).status_code == 200
    assert await _tier_of(db_session, account) == "tier_1"


async def test_the_studio_answer_reaches_the_suggestions_through_the_audit_callback(api, db_session, monkeypatch):
    admin = await _who(db_session, "ceo")
    await make_account(db_session, name="Nova Corp", domain="novacorp.com")
    await api.post("/api/v2/marketing/control/audits/load", headers={**bearer(admin), **MARKETING})

    class Studio:
        async def run_agent(self, access, *, agent_id, query, metadata):
            self.metadata = metadata

    studio = Studio()

    async def access(session):
        return AgentAccess(api_key="k", api_secret="s", user_id=None, callback_url="x", callback_token="service-1")

    async def token_ok(session, presented):
        return presented == "service-1"

    monkeypatch.setattr(audits_run, "studio_client", lambda: studio)
    monkeypatch.setattr(audits_run.connection, "agent_access", access)
    monkeypatch.setattr(audits_callback.connection, "token_ok", token_ok)
    await audits_run.set_enabled(db_session, True)
    await db_session.commit()
    base = "/api/v2/marketing/control/audits"
    assert (await api.post(f"{URL}/proposals/run", headers=bearer(admin))).status_code == 422  # no agent id yet
    assert (await api.get(f"{URL}/proposals", headers=bearer(admin))).json()["can_run"] is False
    await db_session.execute(text("UPDATE mp_audit SET agent_id = 'abc', enabled = true WHERE key = 'tier1_propose'"))
    await db_session.commit()
    listed = (await api.get(f"{URL}/proposals", headers=bearer(admin))).json()
    assert listed["can_run"] is True, listed["why_not"]
    await api.post(f"{URL}/proposals/run", headers=bearer(admin))
    answer = {"requestMetadata": {"metadata": {"crm_run_id": studio.metadata["crm_run_id"]}}, "agent_response": {"result": json.dumps({"proposals": [{"account": "Nova Corp", "domain": "novacorp.com", "action": "add", "reason": "Two meetings"}], "summary": "1"})}}
    assert (await api.post(f"{base}/callback", json=answer, headers=TOKEN)).status_code == 200
    rows = (await api.get(f"{URL}/proposals", headers=bearer(admin))).json()["rows"]
    assert [r["account_name"] for r in rows] == ["Nova Corp"] and (await db_session.execute(text("SELECT count(*) FROM mp_finding"))).scalar() == 0  # suggestions, not findings


async def test_suggestions_for_excluded_customers_or_unsafe_links_are_dropped_and_a_replacement_lands_in_one_step(api, db_session, monkeypatch):
    ceo = await _who(db_session, "ceo")
    left = await make_account(db_session, name="Left Out Co", domain="leftout.com", abm_excluded_reason="Competitor of a client")
    fine = await make_account(db_session, name="Fine Co", domain="fine.com")
    old = await make_account(db_session, name="Old Co", domain="oldco.com", abm_tier="tier_1")
    await api.post("/api/v2/marketing/control/audits/load", headers={**bearer(ceo), **MARKETING})
    run = await _run(db_session, None)
    new, skipped = await proposals.take_in(db_session, run, {"proposals": [
        {"account": "Left Out Co", "domain": "leftout.com", "action": "add", "reason": "Fits"},
        {"account": "Old Co", "domain": "oldco.com", "action": "add", "reason": "Already on it"},
        {"account": "Fine Co", "domain": "fine.com", "action": "replace", "replaces": "Old Co", "reason": "Meetings", "evidence_url": "javascript:alert(1)"},
    ]})
    await db_session.commit()
    assert (new, skipped) == (1, 2)  # the excluded account and the one already Tier 1 are not suggested
    row = (await api.get(f"{URL}/proposals", headers=bearer(ceo))).json()["rows"][0]
    assert row["account_name"] == "Fine Co" and row["evidence_url"] is None  # a javascript: link is dropped
    # the excluded state can change after the suggestion: approving then refuses
    await db_session.execute(text("UPDATE companies SET abm_excluded_reason = 'Now excluded' WHERE id = :a"), {"a": fine})
    await db_session.commit()
    assert (await api.post(f"{URL}/proposals/{row['id']}/decision", json={"approve": True}, headers=bearer(ceo))).status_code == 422
    assert await _tier_of(db_session, old) == "tier_1" and await _tier_of(db_session, fine) is None  # nothing half-applied
    await db_session.execute(text("UPDATE companies SET abm_excluded_reason = NULL WHERE id = :a"), {"a": fine})
    await db_session.commit()
    assert (await api.post(f"{URL}/proposals/{row['id']}/decision", json={"approve": True}, headers=bearer(ceo))).status_code == 200
    assert await _tier_of(db_session, old) is None and await _tier_of(db_session, fine) == "tier_1"
    assert (await api.post(f"{URL}/proposals/{row['id']}/decision", json={"approve": True}, headers=bearer(ceo))).status_code == 409
    assert left


async def test_only_approvers_or_marketing_admins_start_a_tier_1_run(api, db_session):
    mkt, ceo = await _who(db_session, "marketing"), await _who(db_session, "ceo")
    await api.post("/api/v2/marketing/control/audits/load", headers={**bearer(ceo), **MARKETING})
    assert (await api.post(f"{URL}/proposals/run", headers=bearer(mkt))).status_code == 403
    assert (await api.post(f"{URL}/proposals/run", headers=bearer(ceo))).status_code != 403
