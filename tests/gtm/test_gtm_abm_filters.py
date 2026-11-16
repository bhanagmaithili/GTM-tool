"""Tier 1 and segment filters (G-04, second pass): the accounts list, a sequence's results, the meetings list and an event's account list.
Read only: each narrows what it shows to accounts on an ABM tier and/or in a segment (the account's Sales motion); __empty__ means not set."""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import update

from gtm.modules.accounts.models import AccountRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_events_accounts import approve_all, make_event, who
from tests.gtm.test_gtm_sequences import CALL, automatic_sequences, live  # noqa: F401  (the fixture makes new sequences automatic)


async def _tiered(db_session):
    """Acme: Tier 1, M1. Beta: Tier 2, M2. Gamma: no tier, no motion."""
    acme = await make_account(db_session, name="Acme Health", domain="acmehealth.com")
    beta = await make_account(db_session, name="Beta Insurance", domain="betainsurance.com")
    gamma = await make_account(db_session, name="Gamma Plain", domain="gammaplain.com")
    await db_session.execute(update(AccountRecord).where(AccountRecord.id == acme).values(abm_tier="tier_1", motion="M1"))
    await db_session.execute(update(AccountRecord).where(AccountRecord.id == beta).values(abm_tier="tier_2", motion="M2"))
    await db_session.commit()
    return acme, beta, gamma


async def test_the_accounts_list_filters_by_abm_tier(api, db_session):
    _, token = await who(db_session)
    await _tiered(db_session)
    names = lambda r: sorted(i["name"] for i in r.json()["items"])  # noqa: E731
    assert names(await api.get("/api/v2/accounts?abm_tier=tier_1", headers=token)) == ["Acme Health"]
    assert names(await api.get("/api/v2/accounts?abm_tier=tier_1&abm_tier=tier_2", headers=token)) == ["Acme Health", "Beta Insurance"]
    assert names(await api.get("/api/v2/accounts?abm_tier=__empty__", headers=token)) == ["Gamma Plain"]


async def test_a_sequences_results_can_be_narrowed_to_tier_1_and_a_segment(api, db_session):
    rep_id = await make_user(db_session, role="sdr", name="Jacob Rao")
    rep = bearer(token_for(rep_id, "sdr"))
    acme, beta, gamma = await _tiered(db_session)
    sequence = await live(api, rep, [CALL])
    people = [await make_prospect(db_session, account, sdr_id=rep_id) for account in (acme, beta, gamma)]
    await api.post(f"/api/v2/sequences/{sequence}/enroll", json={"prospect_ids": [str(p) for p in people]}, headers=rep)
    url = f"/api/v2/sequences/{sequence}/results"

    assert (await api.get(url, headers=rep)).json()["enrolled"] == 3
    assert (await api.get(f"{url}?abm_tier=tier_1", headers=rep)).json()["enrolled"] == 1
    assert (await api.get(f"{url}?abm_tier=__empty__", headers=rep)).json()["enrolled"] == 1
    assert (await api.get(f"{url}?segment=M2", headers=rep)).json()["enrolled"] == 1
    assert (await api.get(f"{url}?abm_tier=tier_1&segment=M2", headers=rep)).json()["enrolled"] == 0  # both have to hold


async def test_the_meetings_list_filters_by_tier_and_segment(api, db_session):
    ae = await make_user(db_session, role="ae")
    token = bearer(token_for(ae, "ae"))
    acme, beta, gamma = await _tiered(db_session)
    soon = utc_now_naive() + timedelta(days=2)
    for title, account, domain in (("Acme call", acme, "acmehealth.com"), ("Beta call", beta, "betainsurance.com"), ("Gamma call", gamma, "gammaplain.com")):
        now = utc_now_naive()
        await insert_row(db_session, "meetings", title=title, company_id=account, deal_id=await make_deal(db_session, account, name=title), scheduled_at=soon, owner_user_id=ae, attendees=json.dumps([{"email": f"buyer@{domain}"}]),
                         status="scheduled", meeting_type="discovery", manually_linked=False, is_internal=False, created_at=now, updated_at=now)  # fmt: skip
    titles = lambda r: sorted(i["title"] for i in r.json()["items"])  # noqa: E731
    base = "/api/v2/meetings?scope=team&internal=include&view=upcoming"
    assert len(titles(await api.get(base, headers=token))) == 3
    assert titles(await api.get(f"{base}&abm_tier=tier_1", headers=token)) == ["Acme call"]
    assert titles(await api.get(f"{base}&segment=M2", headers=token)) == ["Beta call"]
    assert titles(await api.get(f"{base}&abm_tier=__empty__", headers=token)) == ["Gamma call"]


async def test_an_events_account_list_filters_by_tier_and_segment(api, db_session):
    _, token = await who(db_session)
    acme, beta, gamma = await _tiered(db_session)
    event = await make_event(db_session)
    rows = [{"company": "Acme Health", "domain": "acmehealth.com"}, {"company": "Beta Insurance", "domain": "betainsurance.com"}, {"company": "Gamma Plain", "domain": "gammaplain.com"}]
    assert (await api.post(f"/api/v2/events/{event}/accounts/import", json={"rows": rows}, headers=token)).status_code == 201
    await approve_all(db_session)
    url = f"/api/v2/events/{event}/accounts"
    names = lambda r: sorted(i["name"] for i in r.json()["items"])  # noqa: E731
    everyone = (await api.get(url, headers=token)).json()
    assert everyone["total"] == 3 and {i["name"]: i["abm_tier"] for i in everyone["items"]}["Acme Health"] == "tier_1"
    assert names(await api.get(f"{url}?abm_tier=tier_1", headers=token)) == ["Acme Health"]
    assert names(await api.get(f"{url}?segment=M2", headers=token)) == ["Beta Insurance"]
    assert names(await api.get(f"{url}?abm_tier=__empty__&segment=__empty__", headers=token)) == ["Gamma Plain"]
    assert (await api.get(f"{url}?abm_tier=tier_1", headers=token)).json()["total"] == 3  # the counts stay the whole list's
