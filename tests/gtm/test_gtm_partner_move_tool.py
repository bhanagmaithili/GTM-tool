"""The 46.11 tool that moves sales deals to Partnerships: a dry run writes nothing, a move keeps the sales stage as a note
and in the history, the account's sales AE and SDR stay, only the partnerships team can have the deal, and running it
again changes nothing."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from gtm.tools.move_deals_to_partners import Move, Refused, parse_move, run
from tests.gtm.factories import make_account, make_deal, make_user

MAP = {"new_stage_18": "p_identified", "demo_scheduled": "p_first_meeting_scheduled"}


async def _team(session) -> tuple[uuid.UUID, uuid.UUID]:
    shahruk = await make_user(session, role="admin", name="Shahruk", email="shahruk@beacon.li")
    anand = await make_user(session, role="admin", name="Anandraj Adhikey", email="anand@beacon.li")
    for user_id in (shahruk, anand):
        await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": user_id})
    return shahruk, anand


async def _sales_deal(session, name="Devsinc", stage="new_stage_18") -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    ae, sdr = await make_user(session, role="ae", name="Bhavya"), await make_user(session, role="sdr", name="Jacob")
    account = await make_account(session, name=name, domain=f"{uuid.uuid4().hex[:8]}.com", assigned_to_id=ae, sdr_id=sdr)
    deal = await make_deal(session, account, name=f"{name} - Beacon", stage=stage, assigned_to_id=ae, sdr_id=sdr)
    return deal, account, ae, sdr


async def _deal(session, deal_id):
    return (await session.execute(text("SELECT workspace, stage, assigned_to_id, sdr_id FROM deals WHERE id = :id"), {"id": deal_id})).one()


async def _counts(session, deal_id) -> tuple[int, int, int]:
    row = (await session.execute(text(
        "SELECT (SELECT count(*) FROM deal_stage_history WHERE deal_id = :id), (SELECT count(*) FROM deal_stage_note WHERE deal_id = :id), "
        "(SELECT count(*) FROM activities WHERE deal_id = :id AND type = 'field_change')"
    ), {"id": deal_id})).one()  # fmt: skip
    return row[0], row[1], row[2]


async def test_a_dry_run_shows_the_move_and_writes_nothing(db_session):
    await _team(db_session)
    deal, *_ = await _sales_deal(db_session)
    lines = await run(db_session, [Move("Devsinc", "shahruk@beacon.li", "anand@beacon.li")], MAP, apply=False)
    assert lines[0] == "Would move, nothing changed: 1 deals to Partnerships"
    assert any("Devsinc | new_stage_18 -> p_identified | owner Bhavya -> Shahruk | SDR Jacob -> Anandraj Adhikey | account AE / SDR Bhavya / Jacob, unchanged" in line for line in lines)
    row = await _deal(db_session, deal)
    assert (row.workspace, row.stage) == ("sales", "new_stage_18") and await _counts(db_session, deal) == (0, 0, 0)


async def test_a_move_keeps_the_sales_stage_in_the_history_and_a_note_and_the_account_keeps_its_ae_and_sdr(db_session):
    shahruk, anand = await _team(db_session)
    deal, account, ae, sdr = await _sales_deal(db_session, "Hitachi Vantara", "demo_scheduled")
    await run(db_session, [Move(str(deal), "anand@beacon.li", "shahruk@beacon.li")], MAP, apply=True)
    row = await _deal(db_session, deal)
    assert (row.workspace, row.stage, row.assigned_to_id, row.sdr_id) == ("partner", "p_first_meeting_scheduled", anand, shahruk)
    history = (await db_session.execute(text("SELECT from_stage, to_stage, source FROM deal_stage_history WHERE deal_id = :id"), {"id": deal})).one()
    assert tuple(history) == ("demo_scheduled", "p_first_meeting_scheduled", "partner_move")
    note = (await db_session.execute(text("SELECT from_stage, to_stage, moved_by, note FROM deal_stage_note WHERE deal_id = :id"), {"id": deal})).one()
    assert (note.from_stage, note.to_stage, note.moved_by) == ("demo_scheduled", "p_first_meeting_scheduled", "agent") and "In Sales it was at demo_scheduled" in note.note
    owners = (await db_session.execute(text("SELECT assigned_to_id, sdr_id FROM companies WHERE id = :id"), {"id": account})).one()
    assert tuple(owners) == (ae, sdr)


async def test_only_the_partnerships_team_can_have_the_deal_and_then_nothing_moves(db_session):
    await _team(db_session)
    deal, _, ae, _ = await _sales_deal(db_session)
    await _sales_deal(db_session, "Mako IT Lab")
    salesperson = (await db_session.execute(text("SELECT email FROM users WHERE id = :id"), {"id": ae})).scalar_one()
    with pytest.raises(Refused, match="isn't on the partnerships team"):
        await run(db_session, [Move("Mako IT Lab", "shahruk@beacon.li", "anand@beacon.li"), Move("Devsinc", salesperson, "anand@beacon.li")], MAP, apply=True)
    assert (await _deal(db_session, deal)).workspace == "sales"


async def test_a_stage_with_no_partner_stage_stops_the_run(db_session):
    await _team(db_session)
    await _sales_deal(db_session, stage="poc_wip")
    with pytest.raises(Refused, match="no partner stage for poc_wip"):
        await run(db_session, [Move("Devsinc", "shahruk@beacon.li", "anand@beacon.li")], MAP, apply=False)


async def test_running_it_again_changes_nothing(db_session):
    await _team(db_session)
    deal, *_ = await _sales_deal(db_session)
    move = [Move("Devsinc", "shahruk@beacon.li", "anand@beacon.li")]
    await run(db_session, move, MAP, apply=True)
    once = await _counts(db_session, deal)
    lines = await run(db_session, move, MAP, apply=True)
    assert lines[0] == "Moved: 0 deals to Partnerships" and any("already in Partnerships at p_identified, left as it is" in line for line in lines)
    assert await _counts(db_session, deal) == once == (1, 1, 1)


def test_a_move_is_deal_owner_and_sdr():
    assert parse_move("Devsinc = Shahruk@beacon.li, anand@beacon.li") == Move("Devsinc", "shahruk@beacon.li", "anand@beacon.li")
