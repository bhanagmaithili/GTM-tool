"""Moving one rep's sales accounts to others (Rakesh, 4 Nov): from a map, row by row, or round-robin; dry run first."""
from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from sqlalchemy import select, text

from gtm.modules.accounts.models import AccountRecord, CompanyWorkspaceRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import workspace
from gtm.tools import reassign_owner
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user

NOW = datetime(2026, 11, 4, 12)


async def _people(session):
    names = ("Shahruk Khan", "Bhavya Mukkera", "Pravalika Jamalpur", "Sandeep Sinha")
    return [await make_user(session, role="ae", name=name, email=f"{name.split()[0].lower()}.{uuid.uuid4().hex[:4]}@beacon.li") for name in names]


def _map(tmp_path, *rows) -> object:
    path = tmp_path / "map.csv"
    path.write_text("account,slot,to_user,action\n" + "\n".join(",".join(row) for row in rows) + "\n")
    return path


async def test_a_map_moves_each_row_and_nothing_else(db_session, tmp_path):
    shahruk, bhavya, pravalika, sandeep = await _people(db_session)
    sdr = await make_user(db_session, role="sdr", name="Sdr Person")
    gep = await make_account(db_session, name="GEP", assigned_to_id=shahruk, sdr_id=sdr)
    live = await make_deal(db_session, gep, name="GEP - PS", stage="demo_done", assigned_to_id=shahruk)
    won = await make_deal(db_session, gep, name="GEP - old", stage="closed_won", assigned_to_id=shahruk)
    person = await make_prospect(db_session, gep, assigned_to_id=shahruk)
    aderant = await make_account(db_session, name="Aderant", assigned_to_id=bhavya, sdr_id=shahruk)
    conga = await make_account(db_session, name="Conga", assigned_to_id=sandeep)
    reprospect = await make_deal(db_session, conga, name="Conga - Reprospect", stage="reprospect", assigned_to_id=shahruk)
    pwc = await make_account(db_session, name="PWC", sdr_id=shahruk)
    cold = await make_deal(db_session, pwc, name="PWC - Cold", stage="cold", assigned_to_id=pravalika, value=100000)
    alpha = await make_account(db_session, name="Alpha", assigned_to_id=shahruk)
    beta = await make_account(db_session, name="Beta", assigned_to_id=shahruk)
    untouched = await make_account(db_session, name="Capillary", assigned_to_id=shahruk)
    await db_session.commit()
    path = _map(tmp_path, ("GEP", "ae", "Bhavya", "move"), ("Aderant", "sdr", "Bhavya", "move"), ("Conga", "ae", "Pravalika", "deal_only"), ("PWC", "", "", "to_partnerships"),
                ("Alpha", "ae", "", "round_robin"), ("Beta", "ae", "", "round_robin"))  # fmt: skip

    lines = await reassign_owner.run(db_session, source="Shahruk Khan", to=["Bhavya", "Pravalika", "Sandeep"], map_path=path)
    await db_session.rollback()
    text_ = "\n".join(lines)
    assert "dry run, nothing changed" in lines[0] and "6 accounts" in lines[0]
    assert "GEP | move | AE: Shahruk Khan -> Bhavya Mukkera | 1 prospects follow | deals moving: GEP - PS (Demo Done)" in text_
    assert "PWC | to_partnerships" in text_ and "PWC - Cold (Cold -> partner Dormant, owner Pravalika Jamalpur unchanged)" in text_
    assert "Totals:" in text_
    assert (await db_session.get(AccountRecord, gep, populate_existing=True)).assigned_to_id == shahruk

    await reassign_owner.run(db_session, source="Shahruk Khan", to=["Bhavya", "Pravalika", "Sandeep"], map_path=path, apply_it=True)
    db_session.expire_all()
    assert (await db_session.get(AccountRecord, gep)).assigned_to_id == bhavya
    assert (await db_session.get(ProspectRecord, person)).assigned_to_id == bhavya
    assert ((await db_session.get(DealRecord, live)).assigned_to_id, (await db_session.get(DealRecord, won)).assigned_to_id) == (bhavya, shahruk)
    assert (await db_session.get(AccountRecord, aderant)).sdr_id == bhavya
    assert ((await db_session.get(AccountRecord, conga)).assigned_to_id, (await db_session.get(DealRecord, reprospect)).assigned_to_id) == (sandeep, pravalika)
    moved = await db_session.get(DealRecord, cold, execution_options=workspace.ALL_WORKSPACES)
    assert (moved.workspace, moved.stage, moved.assigned_to_id) == ("partner", "p_dormant", pravalika)
    assert (await db_session.scalar(select(CompanyWorkspaceRecord.ae_id).where(CompanyWorkspaceRecord.company_id == pwc))) == shahruk
    # By load at the run: Pravalika had none, then all three had one, so it goes in name order.
    assert [(await db_session.get(AccountRecord, a)).assigned_to_id for a in (alpha, beta)] == [pravalika, bhavya]
    assert (await db_session.get(AccountRecord, untouched)).assigned_to_id == shahruk
    bells = (await db_session.execute(text("SELECT count(*) FROM notifications WHERE type = 'account_nudge' AND title = :t"), {"t": reassign_owner.ASSIGNED_TITLE})).scalar()
    assert bells >= 3


async def test_a_map_that_doesnt_fit_stops_with_nothing_changed(db_session, tmp_path):
    shahruk, bhavya, _, _ = await _people(db_session)
    await make_account(db_session, name="Twin", assigned_to_id=shahruk)
    await make_account(db_session, name="Twin", assigned_to_id=shahruk)
    await make_account(db_session, name="Theirs", assigned_to_id=bhavya)
    await db_session.commit()
    cases = [("Nowhere", "matches 0 accounts"), ("Twin", "matches 2 accounts"), ("Theirs", "isn't Shahruk Khan")]
    for name, said in cases:
        with pytest.raises(reassign_owner.Stop, match=said):
            await reassign_owner.run(db_session, source="Shahruk Khan", to=[], map_path=_map(tmp_path, (name, "ae", "Bhavya", "move")))


async def test_without_a_map_it_keeps_partner_accounts_and_late_or_won_deals(db_session):
    shahruk, bhavya, pravalika, sandeep = await _people(db_session)
    qualified = await make_account(db_session, name="VitalEdge", assigned_to_id=shahruk)
    await make_deal(db_session, qualified, stage="qualified_lead", assigned_to_id=shahruk)
    churned = await make_account(db_session, name="Zluri", assigned_to_id=shahruk)
    await make_deal(db_session, churned, stage="churned", assigned_to_id=shahruk)
    partner = await make_account(db_session, name="Partner Co", assigned_to_id=shahruk)
    db_session.add(CompanyWorkspaceRecord(id=uuid.uuid4(), company_id=partner, workspace="partner", ae_id=shahruk, partner_types=[], platforms=[], created_at=NOW, updated_at=NOW))
    plain = await make_account(db_session, name="Cendyn", assigned_to_id=shahruk)
    await db_session.commit()
    lines = await reassign_owner.run(db_session, source="Shahruk Khan", to=["Bhavya", "Pravalika", "Sandeep"], map_path=None, keep_from="Qualified lead")
    text_ = "\n".join(lines)
    assert "VitalEdge | kept: a deal at Qualified Lead" in text_ and "Zluri | kept: a deal at Churned" in text_
    assert "Partner Co" not in text_ and "Cendyn | round_robin | AE ->" in text_ and "1 accounts" in lines[0]
    assert plain


async def test_the_shahruk_map_finds_every_account_whatever_the_case(db_session):
    """Every row of the real map against accounts named in other cases and with stray spaces, as the CRM has some ("zywave")."""
    from pathlib import Path

    shahruk, bhavya, pravalika, sandeep = await _people(db_session)
    await make_user(db_session, role="ae", name="John Demko")
    path = Path("gtm/tools/maps/shahruk_2026-11-04.csv")
    rows = reassign_owner.read_map(path)
    # Descartes' "vertex" shares the name: the row spelled "Vertex" takes the one spelled so.
    decoy = await make_account(db_session, name="vertex", assigned_to_id=shahruk)
    for index, row in enumerate(rows):
        name = row.account if row.account == "Vertex" else f"  {row.account.lower()} " if index % 2 else row.account.upper()
        if row.action == "deal_only":
            account = await make_account(db_session, name=name, assigned_to_id=sandeep)
            await make_deal(db_session, account, name=f"{row.account} - Reprospect", stage="reprospect", assigned_to_id=shahruk)
        elif row.action == "to_partnerships":
            account = await make_account(db_session, name=name, sdr_id=shahruk)
            await make_deal(db_session, account, name=f"{row.account} - Cold", stage="cold", assigned_to_id=pravalika, value=100000)
        elif row.slot == "sdr":
            await make_account(db_session, name=name, assigned_to_id=bhavya, sdr_id=shahruk)
        elif row.slot == "marketing_ae":
            await make_account(db_session, name=name, assigned_to_id=pravalika, marketing_ae_id=shahruk, marketing_shared_at=datetime(2026, 10, 1))
        else:
            await make_account(db_session, name=name, assigned_to_id=shahruk)
    await db_session.commit()

    lines = await reassign_owner.run(db_session, source="Shahruk Khan", to=["Pravalika", "Bhavya", "Sandeep"], map_path=path)
    assert f"{len(rows)} accounts" in lines[0] and len(rows) == 57
    assert "John Demko" in "\n".join(lines) and "  Vertex | move | MARKETING AE: Shahruk Khan -> Pravalika Jamalpur" in "\n".join(lines)
    assert decoy


async def test_one_run_names_every_row_that_doesnt_match(db_session, tmp_path):
    await _people(db_session)
    await db_session.commit()
    with pytest.raises(reassign_owner.Stop, match="2 map rows don't match one account: 'Nowhere' matches 0 accounts.*'Elsewhere' matches 0"):
        await reassign_owner.run(db_session, source="Shahruk Khan", to=[], map_path=_map(tmp_path, ("Nowhere", "ae", "Bhavya", "move"), ("Elsewhere", "ae", "Bhavya", "move")))


async def test_same_named_accounts_need_the_exact_spelling_or_an_id(db_session, tmp_path):
    shahruk, _, _, _ = await _people(db_session)
    first = await make_account(db_session, name="Acme", assigned_to_id=shahruk)
    second = await make_account(db_session, name="ACME", assigned_to_id=shahruk)
    await make_account(db_session, name="Twins", assigned_to_id=shahruk)
    await make_account(db_session, name="twins", assigned_to_id=shahruk)
    await db_session.commit()
    run = reassign_owner.run
    lines = await run(db_session, source="Shahruk Khan", to=[], map_path=_map(tmp_path, ("ACME", "ae", "Bhavya", "move")))
    assert "  ACME | move" in lines[1]
    with pytest.raises(reassign_owner.Stop, match="no one of them is spelled exactly so"):
        await run(db_session, source="Shahruk Khan", to=[], map_path=_map(tmp_path, ("TWINS", "ae", "Bhavya", "move")))
    path = tmp_path / "ids.csv"
    path.write_text(f"account,slot,to_user,action,account_id\nacme,ae,Bhavya,move,{first}\n")
    lines = await run(db_session, source="Shahruk Khan", to=[], map_path=path)
    assert "  Acme | move" in lines[1] and second


async def test_a_marketing_slot_moves_the_marketing_owner_and_marketing_prospects_only(db_session, tmp_path):
    shahruk, bhavya, pravalika, _ = await _people(db_session)
    vertex = await make_account(db_session, name="Vertex", assigned_to_id=pravalika, marketing_ae_id=shahruk, marketing_shared_at=NOW)
    deal = await make_deal(db_session, vertex, name="Vertex - Demo", stage="demo_done", assigned_to_id=pravalika)
    sales_person = await make_prospect(db_session, vertex, assigned_to_id=pravalika)
    inbound = await make_prospect(db_session, vertex, assigned_to_id=shahruk, lead_origin="marketing")
    await db_session.commit()
    path = _map(tmp_path, ("Vertex", "marketing_ae", "Pravalika", "move"))
    lines = await reassign_owner.run(db_session, source="Shahruk Khan", to=[], map_path=path)
    assert "Vertex | move | MARKETING AE: Shahruk Khan -> Pravalika Jamalpur | 1 marketing prospects follow | deals moving: none" in "\n".join(lines)
    await db_session.rollback()
    await reassign_owner.run(db_session, source="Shahruk Khan", to=[], map_path=path, apply_it=True)
    db_session.expire_all()
    account = await db_session.get(AccountRecord, vertex)
    assert (account.assigned_to_id, account.marketing_ae_id) == (pravalika, pravalika)
    assert (await db_session.get(ProspectRecord, inbound)).assigned_to_id == pravalika
    assert (await db_session.get(ProspectRecord, sales_person)).assigned_to_id == pravalika
    assert (await db_session.get(DealRecord, deal)).assigned_to_id == pravalika
    with pytest.raises(reassign_owner.Stop, match="its MARKETING AE isn't Shahruk Khan"):
        await reassign_owner.run(db_session, source="Shahruk Khan", to=[], map_path=path)
    assert bhavya


async def test_the_shahruk_marketing_map_moves_each_marketing_ae(db_session):
    """Rakesh, 5 Nov: Shahruk's marketing AE on 5 accounts goes to each account's sales AE."""
    from pathlib import Path

    shahruk, _, pravalika, sandeep = await _people(db_session)
    path = Path("gtm/tools/maps/shahruk_marketing_2026-11-05.csv")
    rows = reassign_owner.read_map(path)
    sales = {"Pravalika Jamalpur": pravalika, "Sandeep Sinha": sandeep}
    for row in rows:
        await make_account(db_session, name=row.account, assigned_to_id=sales[row.to_user], marketing_ae_id=shahruk, marketing_shared_at=NOW)
    await db_session.commit()
    lines = await reassign_owner.run(db_session, source="Shahruk Khan", to=[], map_path=path)
    assert "5 accounts" in lines[0] and all(row.slot == "marketing_ae" for row in rows)
    assert "SS&C Technologies | move | MARKETING AE: Shahruk Khan -> Pravalika Jamalpur" in "\n".join(lines)
