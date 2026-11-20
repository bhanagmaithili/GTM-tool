"""Partnerships' own stage rule (Rakesh, 21 Nov 2026): a partner deal at Partner fit confirmed ends what is left of the PARTNERSHIPS campaigns at the account,
only while its own setting is on. Off, nothing changes; Sales' rule, and Sales' campaigns, are as they were."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.outreach import deal_stage_rule as rule
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform import workspace
from gtm.tools import deal_stage_rule as tool
from tests.gtm.factories import bearer, make_account, make_deal, token_for
from tests.gtm.test_gtm_outreach import admin_actor, email_step, enrolled, now, person, rep_actor, sequence_with

LATER = timedelta(minutes=5)
NOTHING = {"paused": 0, "ended": 0, "asked": 0}


async def _status(session, enrollment_id) -> tuple[str, str | None]:
    return (await session.execute(select(EnrollmentRecord.status, EnrollmentRecord.stop_reason).where(EnrollmentRecord.id == enrollment_id))).one()


async def _notes(session, contact) -> list[str]:
    return list((await session.execute(text("SELECT content FROM activities WHERE contact_id = :id AND type = 'note' AND source = 'campaign' ORDER BY created_at"), {"id": contact})).scalars().all())


async def _scene(session, stage: str = "p_fit_confirmed"):
    """Dana in a Partnerships campaign and Mo in a Sales one, at one account; then its PARTNER deal reaches ``stage``."""
    rep = await rep_actor(session)
    account = await make_account(session, name="Partner Co", domain="partnerco.example", assigned_to_id=rep.user_id)
    sequence = await sequence_with(session, rep, [email_step(), email_step(2)], name="Outbound")
    dana, mo = await person(session, rep, account, "Dana"), await person(session, rep, account, "Mo")
    partner_row, sales_row = await enrolled(session, rep, sequence, dana), await enrolled(session, rep, sequence, mo)
    await session.execute(text("UPDATE enrollments SET workspace = 'partner' WHERE id = :id"), {"id": partner_row.id})
    deal = await make_deal(session, account, name="Partner Co - partnership", stage=stage, workspace="partner", stage_entered_at=now() + LATER, assigned_to_id=rep.user_id)
    await session.flush()
    return rep, account, {"Dana": dana, "Mo": mo}, {"partner": partner_row.id, "sales": sales_row.id}, deal


async def test_off_it_changes_nothing_and_counts_what_it_would_end_apart_from_sales(db_session):
    _rep, _account, people, rows, _deal = await _scene(db_session)

    assert await rule.run(db_session, now()) == NOTHING
    found = await rule.would_affect(db_session)

    # Sales' own count is not touched by a partner deal; Partnerships' is beside it, with its own switch.
    assert (found.on, found.would_pause, found.would_end, found.accounts) == (False, 0, 0, 0)
    assert (found.partner.on, found.partner.would_pause, found.partner.would_end, found.partner.would_ask, found.partner.accounts) == (False, 0, 1, 0, 1)
    assert [(await _status(db_session, rows[key]))[0] for key in ("partner", "sales")] == ["active", "active"]
    assert await _notes(db_session, people["Dana"]) == []
    assert "Partnerships' rule (its own switch, --partner) is OFF." in tool.report(found) and "would end 1 Partnerships campaign(s) at 1 account(s)" in "\n".join(tool.report(found))


async def test_sales_rule_on_alone_does_not_act_on_a_partner_deal(db_session):
    _rep, _account, _people, rows, _deal = await _scene(db_session)
    await tool.switch(db_session, True)  # Sales' switch, as it is in production

    assert rule.sides_on(await engine.settings(db_session)) == (workspace.SALES,)
    assert await rule.run(db_session, now()) == NOTHING
    assert [(await _status(db_session, rows[key]))[0] for key in ("partner", "sales")] == ["active", "active"]


async def test_on_partner_fit_confirmed_ends_the_partnerships_campaigns_at_the_account_and_leaves_sales_ones(db_session):
    _rep, _account, people, rows, _deal = await _scene(db_session)
    await tool.switch(db_session, True, workspace.PARTNER)

    assert rule.sides_on(await engine.settings(db_session)) == (workspace.PARTNER,)
    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 1, "asked": 0}

    assert await _status(db_session, rows["partner"]) == ("stopped", rule.PARTNER_END_REASON)
    assert await _status(db_session, rows["sales"]) == ("active", None)  # Sales' campaign with a colleague is Sales' own
    assert await _notes(db_session, people["Dana"]) == ["Campaign ended by the CRM: the deal “Partner Co - partnership” reached Partner fit confirmed, which ends early outreach at this account."]
    assert await _notes(db_session, people["Mo"]) == []
    assert await rule.run(db_session, now()) == NOTHING  # once
    # Off again: nothing it did is undone, and nothing more happens.
    await tool.switch(db_session, False, workspace.PARTNER)
    assert await rule.run(db_session, now()) == NOTHING and (await _status(db_session, rows["partner"]))[0] == "stopped"


async def test_a_partner_deal_before_fit_confirmed_ends_and_pauses_nothing_even_when_on(db_session):
    """No Partnerships stage pauses yet: Meeting scheduled is only proposed, and stays inert until Rakesh says."""
    _rep, _account, _people, rows, deal = await _scene(db_session, stage="p_first_meeting_scheduled")
    await db_session.execute(text("INSERT INTO deal_contacts (deal_id, contact_id, role, added_at) SELECT :d, contact_id, 'primary', now() FROM enrollments WHERE id = :e"), {"d": deal, "e": rows["partner"]})
    await tool.switch(db_session, True, workspace.PARTNER)
    await tool.switch(db_session, True)

    assert rule.RULES[workspace.PARTNER].pause_at == ()
    assert await rule.run(db_session, now()) == NOTHING
    assert [(await _status(db_session, rows[key]))[0] for key in ("partner", "sales")] == ["active", "active"]


async def test_both_on_each_pipeline_keeps_its_own_rule(db_session):
    """Sales' Qualified lead still ends every campaign at its account, as before; the partner entry changed nothing about it."""
    rep, account, _people, rows, _deal = await _scene(db_session, stage="p_identified")
    await make_deal(db_session, account, name="Partner Co - Beacon", stage="qualified_lead", stage_entered_at=now() + LATER, assigned_to_id=rep.user_id)
    await tool.switch(db_session, True)
    await tool.switch(db_session, True, workspace.PARTNER)

    assert await rule.run(db_session, now()) == {"paused": 0, "ended": 2, "asked": 0}
    assert await _status(db_session, rows["sales"]) == ("stopped", rule.END_REASON) and await _status(db_session, rows["partner"]) == ("stopped", rule.END_REASON)


async def test_the_admin_count_carries_partnerships_beside_sales(api, db_session):
    _rep, _account, _people, _rows, _deal = await _scene(db_session)
    admin = await admin_actor(db_session)
    await db_session.commit()

    seen = (await api.get("/api/v2/outreach/deal-stage-rule", headers=bearer(token_for(admin.user_id, "admin")))).json()

    assert (seen["on"], seen["would_end"]) == (False, 0)
    assert seen["partner"] == {"on": False, "would_pause": 0, "would_end": 1, "would_ask": 0, "accounts": 1, "capped": False, "partner": None}
