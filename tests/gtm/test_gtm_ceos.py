"""CEOs (Rakesh, 4 Nov): their own view under Prospects, and never added to a campaign by default. A rep can still pick one by hand."""
from __future__ import annotations

import pytest

from gtm.modules.outreach import campaign
from gtm.modules.outreach import settings as outreach_settings
from gtm.modules.prospects.ceo import is_ceo
from gtm.modules.sequences import engine, rules
from gtm.modules.sourcing.models import SourcingAccountRecord
from tests.gtm.factories import bearer, token_for
from tests.gtm.test_gtm_outreach import admin_actor, company_for, now, person, rep_actor


@pytest.mark.parametrize(
    ("title", "ceo"),
    [("CEO", True), ("Founder & CEO", True), ("Co-Founder and Chief Executive Officer", True), ("Group CEO", True), ("CEO, North America", True),
     ("Founder", False), ("President", False), ("Managing Director", False), ("EA to the CEO", False), ("Office of the CEO", False),
     ("Chief of Staff to CEO", False), ("Deputy CEO", False), ("VP Professional Services", False), (None, False)],
)  # fmt: skip
def test_who_counts_as_a_ceo(title, ceo):
    assert is_ceo(title) is ceo


async def test_a_ceo_is_never_ticked_or_added_by_itself_but_a_rep_can_pick_them(db_session):
    rep = await rep_actor(db_session)
    await outreach_settings.default_sequence(db_session, await admin_actor(db_session))
    company = await company_for(db_session, rep)
    ceo = await person(db_session, rep, company, "Cora", role="economic_buyer", title="Founder & CEO", rank=1)
    buyer = await person(db_session, rep, company, "Bea", role="economic_buyer", title="COO", rank=2)
    row = SourcingAccountRecord(section="sales", motion="M1", domain="acme.com", company_name="Acme", status="assigned", company_id=company, assigned_ae_id=rep.user_id, research={}, research_history=[], routing_notes=[], review_loop_state="none")
    db_session.add(row)
    await db_session.flush()
    await campaign.on_assigned(db_session, row, now())

    starts, _ = await campaign.starts_for(db_session, rep, rep.user_id)
    ticked = {item.name: (item.ticked, item.ok) for item in starts[0].contacts}
    assert ticked == {"Cora Lee": (False, True), "Bea Lee": (True, True)}

    conf = await engine.settings(db_session)

    async def checked(**how):
        found = await rules.checks(db_session, actor_id=rep.user_id, is_admin=False, prospect_ids=[ceo, buyer], emails=False, settings=conf, reviewed=True, **how)
        return {check.prospect_id: check for check in found}

    automatic = await checked(automatic=True)
    assert not automatic[ceo].ok and "ceo" in automatic[ceo].blockers and automatic[buyer].ok
    everyone = await checked(everyone=True)
    assert not everyone[ceo].ok and everyone[ceo].blockers == ["ceo"] and everyone[buyer].ok
    by_hand = await checked()
    assert by_hand[ceo].ok


async def test_the_ceos_view_lists_only_ceos(db_session, api):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    ceo = await person(db_session, rep, company, "Cora", title="Chief Executive Officer")
    await person(db_session, rep, company, "Eve", title="Executive Assistant to the CEO")
    await person(db_session, rep, company, "Fay", title="Founder")
    await db_session.commit()
    listed = await api.get("/api/v2/prospects", params={"ceo": "true", "account_id": str(company)}, headers=bearer(token_for(rep.user_id)))
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["items"]] == [str(ceo)]
