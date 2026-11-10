"""The Partnerships migration template and its dry run (Partnerships batch 4, B1). A dry run writes nothing."""
from __future__ import annotations

import io

from openpyxl import Workbook, load_workbook
from sqlalchemy import text

from gtm.modules.partner_import.template import TABS
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for


def _book(**tabs: list[list[str]]) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for tab in TABS:
        rows = tabs.get(tab.name)
        if rows is None:
            continue
        sheet = book.create_sheet(tab.name)
        sheet.append([c.label for c in tab.columns])
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _tab(name: str, *rows: dict[str, str]) -> tuple[str, list[list[str]]]:
    tab = next(t for t in TABS if t.name == name)
    return name, [[row.get(c.key, "") for c in tab.columns] for row in rows]


async def _team(db) -> tuple[str, str, str]:
    admin = await make_user(db, role="ceo", name="Rakesh", email="rakesh@beacon.li")
    ae = await make_user(db, role="ae", name="Shahrukh Ae", email="shahrukh@beacon.li")
    sdr = await make_user(db, role="sdr", name="Anand Sdr", email="anand@beacon.li")
    for person in (ae, sdr):
        await db.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": person})
    return admin, ae, sdr


def _post(api, admin, content: bytes):
    return api.post("/api/v2/migration/partnerships/dry-run", files={"file": ("p.xlsx", content, "application/vnd.ms-excel")}, headers=bearer(token_for(admin, "ceo")))


async def test_the_template_has_every_tab_with_required_columns_and_only_admins_get_it(api, db_session):
    admin, ae, _sdr = await _team(db_session)
    got = await api.get("/api/v2/migration/partnerships/template", headers=bearer(token_for(admin, "ceo")))
    book = load_workbook(io.BytesIO(got.content))
    assert got.status_code == 200 and [t.name for t in TABS] == [name for name in book.sheetnames if name in {t.name for t in TABS}]
    assert book["Partners"]["A1"].font.color.rgb.endswith("C00000") and book["Partners"]["A2"].value.startswith("EXAMPLE")
    assert (await api.get("/api/v2/migration/partnerships/template", headers=bearer(token_for(ae, "ae")))).status_code == 403
    assert (await _post(api, ae, got.content)).status_code == 403


async def test_a_clean_file_is_ready_and_creates_nothing(api, db_session):
    admin, _ae, _sdr = await _team(db_session)
    sheets = dict([
        _tab("Partners", {"domain": "Northwind.example", "name": "Northwind", "owner": "Shahrukh Ae", "sdr": "Anand Sdr", "partner_types": "SI;BrandNew"}),
        _tab("Contacts", {"domain": "northwind.example", "first_name": "Dana", "email": "dana@northwind.example"}),
        _tab("Deals", {"domain": "northwind.example", "deal_name": "Northwind - Partnership", "stage": "Identified", "owner": "shahrukh@beacon.li", "value": "50,000", "close_date": "2026-12-01"}),
        _tab("Activities", {"domain": "northwind.example", "deal_name": "Northwind - Partnership", "date": "2026-11-01", "type": "call", "summary": "Intro call"}),
        ("EXAMPLE", [["x"]]),
    ])
    sheets.pop("EXAMPLE")
    before = (await db_session.execute(text("SELECT (SELECT count(*) FROM companies), (SELECT count(*) FROM deals), (SELECT count(*) FROM company_workspace)"))).one()

    got = (await _post(api, admin, _book(**sheets))).json()

    assert got["ready"] is True and got["errors"] == 0
    by_tab = {t["tab"]: t for t in got["tabs"]}
    assert (by_tab["Partners"]["create"], by_tab["Contacts"]["create"], by_tab["Deals"]["create"], by_tab["Activities"]["create"]) == (1, 1, 1, 1)
    assert "BrandNew" in got["new_tags"]["partner_types"]
    after = (await db_session.execute(text("SELECT (SELECT count(*) FROM companies), (SELECT count(*) FROM deals), (SELECT count(*) FROM company_workspace)"))).one()
    assert tuple(before) == tuple(after)


async def test_every_refusal_is_listed_by_row(api, db_session):
    admin, _ae, _sdr = await _team(db_session)
    await make_user(db_session, role="ae", name="Outside Ae", email="outside@beacon.li")
    sales_company = await make_account(db_session, name="Acme", domain="acme-i.example")
    await make_deal(db_session, sales_company, name="Acme - Beacon", stage="demo_done", assigned_to_id=None)
    sheets = dict([
        _tab("Partners", {"domain": "north.example", "name": "North", "owner": "Anand Sdr"}, {"domain": "south.example", "name": "South", "owner": "Shahrukh Ae", "sdr": "Shahrukh Ae"},
             {"domain": "east.example", "name": "East", "owner": "Nobody Known"}, {"domain": "west.example", "name": "West", "owner": "Outside Ae"}),
        _tab("Contacts", {"domain": "ghost.example", "first_name": "Gus", "email": "gus@ghost.example"}),
        _tab("Deals", {"domain": "south.example", "deal_name": "South - Deal", "stage": "Nonsense", "owner": "Shahrukh Ae", "value": "lots"}),
        _tab("Partner-sourced sales deals", {"sales_deal": "Acme - Beacon", "partner_domain": "south.example", "role": "sourced"}, {"sales_deal": "Missing - Deal", "partner_domain": "south.example", "role": "co_sell"}),
    ])

    got = (await _post(api, admin, _book(**sheets))).json()

    assert got["ready"] is False
    messages = {t["tab"]: " | ".join(i["message"] for i in t["issues"]) for t in got["tabs"]}
    assert "can't be the owner" in messages["Partners"] and "both the owner and the SDR" not in messages["Partners"] and "isn't a person" in messages["Partners"] and "doesn't work in Partnerships" in messages["Partners"]
    assert "ghost.example isn't in the Partners tab" in messages["Contacts"]
    assert "isn't a partner stage" in messages["Deals"] and "isn't a number" in messages["Deals"]
    sourced = next(t for t in got["tabs"] if t["tab"] == "Partner-sourced sales deals")
    assert sourced["update"] == 1 and got["unmatched"] == 1 and [i["kind"] for i in sourced["issues"]] == ["unmatched"]


async def test_example_rows_are_skipped_and_a_missing_required_column_is_named(api, db_session):
    admin, _ae, _sdr = await _team(db_session)
    book = Workbook()
    book.remove(book.active)
    sheet = book.create_sheet("Partners")
    sheet.append(["Partner domain", "Partner name"])
    sheet.append(["EXAMPLE acme.com", "EXAMPLE Acme"])
    out = io.BytesIO()
    book.save(out)
    got = (await _post(api, admin, out.getvalue())).json()
    partners = next(t for t in got["tabs"] if t["tab"] == "Partners")
    assert partners["skipped"] == 1 and partners["rows"] == 0 and any("Owner" in i["message"] for i in partners["issues"])
    assert (await _post(api, admin, b"not a workbook")).status_code == 422


async def test_duplicates_merge_into_what_exists_and_into_earlier_rows_and_nothing_is_written(api, db_session):
    admin, ae, _sdr = await _team(db_session)
    partner = await make_account(db_session, name="Kantata Inc", domain="kantata.example")
    await db_session.execute(text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, tier, partner_types, platforms, created_at, updated_at) VALUES (gen_random_uuid(), :c, 'partner', :ae, 'B', '[]', '[]', now(), now())"), {"c": partner, "ae": ae})
    await make_deal(db_session, partner, name="Kantata - Partnership", stage="p_identified", assigned_to_id=ae)
    await db_session.execute(text("UPDATE deals SET workspace = 'partner' WHERE name = 'Kantata - Partnership'"))
    await make_account(db_session, name="Sales Co", domain="salesco.example")
    sheets = dict([
        _tab("Partners", {"domain": "kantata.example", "name": "Kantata", "owner": "Shahrukh Ae", "tier": "A", "motion": "Implementation Studio"},
             {"domain": "salesco.example", "name": "Sales Co", "owner": "Shahrukh Ae"},
             {"domain": "dup.example", "name": "Dup", "owner": "Shahrukh Ae"}, {"domain": "DUP.example", "name": "Dup", "owner": "Shahrukh Ae", "tier": "B"}),
        _tab("Deals", {"domain": "kantata.example", "deal_name": "Kantata - Partnership", "stage": "Identified", "owner": "Shahrukh Ae", "value": "5000"},
             {"domain": "kantata.example", "deal_name": "Kantata - Second", "stage": "Identified", "owner": "Shahrukh Ae"}),
    ])
    before = (await db_session.execute(text("SELECT (SELECT count(*) FROM companies), (SELECT count(*) FROM deals), (SELECT count(*) FROM company_workspace)"))).one()

    got = (await _post(api, admin, _book(**sheets))).json()

    by = {(m["tab"], m["what"].split(" (")[0]): m for m in got["merges"]}
    kantata = by[("Partners", "Kantata")]
    assert kantata["into"].startswith("Partnerships record") and any(k.startswith("Tier: stays B") for k in kantata["keeps"]) and any(f.startswith("Motion") for f in kantata["fills"])
    assert by[("Partners", "Sales Co")]["into"].startswith("Sales account") and by[("Partners", "Sales Co")]["unsure"]
    assert by[("Partners", "Dup")]["into"] == "Partners row 4" and any(f.startswith("tier") for f in by[("Partners", "Dup")]["fills"])
    assert any(f.startswith("Value") for f in by[("Deals", "Kantata - Partnership")]["fills"])
    assert by[("Deals", "Kantata - Second")]["unsure"]
    assert not any("twice" in i["message"] for t in got["tabs"] for i in t["issues"])
    assert tuple(before) == tuple((await db_session.execute(text("SELECT (SELECT count(*) FROM companies), (SELECT count(*) FROM deals), (SELECT count(*) FROM company_workspace)"))).one())
