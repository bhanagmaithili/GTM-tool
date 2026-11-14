"""B1 with A9b: a row that ends in Partnerships needs a partner SDR; a confirmed move to Sales needs none; a person who works both sides never moves a row by being picked."""
from __future__ import annotations

from gtm.modules.prospect_runs import queueing
from gtm.modules.sourcing import backlog
from gtm.platform.auth import Actor
from tests.gtm.factories import make_account, make_user
from tests.gtm.sourcing_helpers import NOW
from tests.gtm.test_gtm_partner_sourcing_flow import _grant, _row


async def _scene(db_session, monkeypatch):
    monkeypatch.setattr(queueing, "automatic_allowed", lambda: False)
    admin = await make_user(db_session, role="admin", name="Annie")
    actor = Actor(user_id=admin, email="annie@beacon.li", name="Annie", role="admin")
    sales_ae = await make_user(db_session, role="ae", name="Sandeep")
    partner_ae = await make_user(db_session, role="ae", name="Shahruk")
    await _grant(db_session, partner_ae, "partner_workspace")
    return actor, admin, sales_ae, partner_ae


async def test_a_row_moving_to_partnerships_with_no_partner_sdr_is_refused_but_a_move_to_sales_needs_none(db_session, monkeypatch):
    actor, admin, sales_ae, partner_ae = await _scene(db_session, monkeypatch)
    sales_row = await _row(db_session, "plainsales.com", section="sales", company_id=await make_account(db_session, name="Plain", domain="plainsales.com"))
    out = await backlog.assign(db_session, actor, {"partner", "sales"}, [sales_row.id], partner_ae, NOW, confirm_move=True)
    assert out.changed == 0 and "SDR" in out.skipped[0]["reason"] and sales_row.section == "sales"
    partner_row = await _row(db_session, "northwind.com", company_id=await make_account(db_session, name="Northwind", domain="northwind.com"))
    moved = await backlog.assign(db_session, actor, {"partner", "sales"}, [partner_row.id], sales_ae, NOW, confirm_move=True)
    assert moved.changed == 1 and partner_row.section == "sales"


async def test_with_a_partner_sdr_in_settings_the_move_to_partnerships_goes_through_and_a_both_sides_admin_never_moves_a_row(db_session, monkeypatch):
    from gtm.modules.sourcing import settings as sourcing_settings

    actor, admin, sales_ae, partner_ae = await _scene(db_session, monkeypatch)
    sdr = await make_user(db_session, role="sdr", name="Pat")
    await _grant(db_session, sdr, "partner_workspace")
    await sourcing_settings.save_partner_sdr(db_session, admin, sdr)
    sales_row = await _row(db_session, "plainsales.com", section="sales", company_id=await make_account(db_session, name="Plain", domain="plainsales.com"))
    assert (await backlog.assign(db_session, actor, {"partner", "sales"}, [sales_row.id], partner_ae, NOW, confirm_move=True)).changed == 1 and sales_row.section == "partner"
    partner_row = await _row(db_session, "northwind.com", company_id=await make_account(db_session, name="Northwind", domain="northwind.com"))
    lead = await make_user(db_session, role="admin", name="Lead")  # holds Partnerships by role
    assert (await backlog.assign(db_session, actor, {"partner", "sales"}, [partner_row.id], lead, NOW)).changed == 1  # no confirmation asked: it did not move
    assert partner_row.section == "partner"
