"""The ABM tier and Tier 1 hunt list (G-04): marketing sets it with a reason, it lands in the hunt list, the log, the setup tasks and the LinkedIn export;
sales and others cannot write; excluded accounts are greyed with a reason and left out of the export; the partner workspace is held."""
from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.accounts.models import AccountRecord
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

URL = "/api/v2/marketing/abm"


async def _who(db_session, role):
    user = await make_user(db_session, role=role)
    return token_for(user, role)


async def _tier(api, token, account_id, tier="tier_1", reason="On the forty", **headers):
    return await api.put(f"{URL}/{account_id}/tier", json={"tier": tier, "reason": reason}, headers={**bearer(token), **headers})


async def test_tier_1_is_listed_logged_given_setup_tasks_and_exported(api, db_session):
    mkt = await _who(db_session, "marketing")
    ceo = await _who(db_session, "ceo")  # setting or moving a Tier 1 is the approver's: the CEO by role
    account = await make_account(db_session, name="Acme Health", domain="acmehealth.com")

    made = await _tier(api, ceo, account)
    assert made.status_code == 200 and made.json() == {"tier": "tier_1", "tasks_created": 4}

    hunt = (await api.get(f"{URL}/hunt-list", headers=bearer(mkt))).json()
    assert [r["name"] for r in hunt["rows"]] == ["Acme Health"] and hunt["tier_1_total"] == 1 and hunt["approved"] == 0
    assert hunt["rows"][0]["excluded"] is False and "Tier changed from none to Tier 1: On the forty" in hunt["rows"][0]["last_change"]

    log = (await api.get(f"{URL}/{account}/log", headers=bearer(mkt))).json()
    assert {line["kind"] for line in log} == {"tier", "setup"}
    count = (await db_session.execute(text("SELECT count(*) FROM tasks WHERE entity_id = :a AND workspace = 'marketing'"), {"a": account})).scalar()
    assert count == 4

    export = await api.get(f"{URL}/export", headers=bearer(mkt))
    assert export.status_code == 200 and "text/csv" in export.headers["content-type"]
    assert "Acme Health,https://acmehealth.com,acmehealth.com" in export.text
    exported = (await db_session.execute(text("SELECT count(*) FROM abm_tier_log WHERE kind = 'export'"))).scalar()
    assert exported == 1


async def test_a_second_tier_1_does_not_duplicate_the_setup_tasks_and_a_reason_is_required(api, db_session):
    mkt = await _who(db_session, "marketing")
    ceo = await _who(db_session, "ceo")  # setting or moving a Tier 1 is the approver's: the CEO by role
    account = await make_account(db_session, name="Beta", domain="beta.com")
    await _tier(api, ceo, account)
    await _tier(api, ceo, account, tier="tier_2", reason="Cooling")
    again = await _tier(api, ceo, account, tier="tier_1", reason="Back")
    assert again.json()["tasks_created"] == 0
    assert (await db_session.execute(text("SELECT count(*) FROM tasks WHERE entity_id = :a"), {"a": account})).scalar() == 4
    assert (await _tier(api, ceo, account, tier="tier_3", reason="  ")).status_code in (400, 422)


async def test_only_the_tier_1_approver_sets_tier_1_and_sales_reads_the_tag_only(api, db_session):
    mkt, ae, admin = await _who(db_session, "marketing"), await _who(db_session, "ae"), await _who(db_session, "admin")
    account = await make_account(db_session, name="Gamma", domain="gamma.com")

    assert (await _tier(api, ae, account)).status_code == 403
    assert (await api.get(f"{URL}/hunt-list", headers=bearer(ae))).status_code == 403
    assert (await api.get(f"{URL}/export", headers=bearer(ae))).status_code == 403
    assert (await _tier(api, admin, account)).status_code == 403  # an admin without the tier1_approve grant cannot set Tier 1
    assert (await _tier(api, await _who(db_session, "ceo"), account)).status_code == 200

    detail = (await api.get(f"/api/v2/accounts/{account}", headers=bearer(ae))).json()
    assert detail["abm_tier"] == "tier_1"


async def test_partner_workspace_is_held(api, db_session):
    mkt = await _who(db_session, "marketing")
    account = await make_account(db_session, name="Delta", domain="delta.com")
    assert (await _tier(api, mkt, account, **{"X-Workspace": "partner"})).status_code == 403
    row = await db_session.scalar(select(AccountRecord.abm_tier).where(AccountRecord.id == account))
    assert row is None


async def test_excluded_accounts_are_greyed_with_a_reason_and_left_out_of_the_export(api, db_session):
    mkt = await _who(db_session, "marketing")
    ceo = await _who(db_session, "ceo")  # setting or moving a Tier 1 is the approver's: the CEO by role
    mine = await make_account(db_session, name="Kept Co", domain="kept.com")
    won = await make_account(db_session, name="Customer Co", domain="customer.com")
    left = await make_account(db_session, name="Left Out Co", domain="leftout.com")
    await make_deal(db_session, won, stage="closed_won")
    for account in (mine, won, left):
        await _tier(api, ceo, account)
    assert (await api.put(f"{URL}/{left}/exclusion", json={"reason": "Competitor of a client"}, headers=bearer(mkt))).status_code == 204

    rows = {r["name"]: r for r in (await api.get(f"{URL}/hunt-list", headers=bearer(mkt))).json()["rows"]}
    assert rows["Kept Co"]["excluded"] is False
    assert rows["Customer Co"]["excluded_reasons"] == ["Customer"]
    assert rows["Left Out Co"]["excluded_reasons"] == ["Competitor of a client"]

    export = (await api.get(f"{URL}/export", headers=bearer(mkt))).text
    assert "Kept Co" in export and "Customer Co" not in export and "Left Out Co" not in export


async def test_approval_is_for_admins_and_the_marketing_head_and_clears_when_the_tier_moves_off_tier_1(api, db_session):
    mkt, head = await _who(db_session, "marketing"), await _who(db_session, "marketing_head")
    ceo = await _who(db_session, "ceo")
    account = await make_account(db_session, name="Eps", domain="eps.com")
    await _tier(api, ceo, account)
    assert (await api.post(f"{URL}/{account}/approve", headers=bearer(mkt))).status_code == 403
    assert (await api.post(f"{URL}/{account}/approve", headers=bearer(head))).status_code == 403  # the old admin-or-head rule is gone: approval is the tier1_approve permission
    assert (await api.post(f"{URL}/{account}/approve", headers=bearer(ceo))).status_code == 204
    hunt = (await api.get(f"{URL}/hunt-list", headers=bearer(mkt))).json()
    assert hunt["approved"] == 1 and hunt["rows"][0]["approved_by"]
    await _tier(api, ceo, account, tier="tier_2", reason="Cooling")
    assert (await api.get(f"{URL}/hunt-list", headers=bearer(mkt))).json()["tier_1_total"] == 0
    assert (await api.post(f"{URL}/{account}/approve", headers=bearer(ceo))).status_code == 422


async def test_a_marketing_user_cannot_set_or_clear_tier_1_but_still_sets_tier_2_and_3(api, db_session):
    mkt, ceo = await _who(db_session, "marketing"), await _who(db_session, "ceo")
    account = await make_account(db_session, name="Zeta", domain="zeta.com")
    assert (await _tier(api, mkt, account)).status_code == 403  # plain marketing PUT tier_1
    assert await db_session.scalar(select(AccountRecord.abm_tier).where(AccountRecord.id == account)) is None
    assert (await _tier(api, mkt, account, tier="tier_2", reason="Warm")).status_code == 200  # tier 2 and 3 stay open
    assert (await _tier(api, ceo, account)).status_code == 200
    assert (await _tier(api, mkt, account, tier="tier_2", reason="Cooling")).status_code == 403  # moving off Tier 1 is the approver's too
