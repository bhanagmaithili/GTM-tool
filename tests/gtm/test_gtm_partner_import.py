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


class _Shared:
    """The test's one session as a session factory, so the tool's per-partner transactions land in it."""

    def __init__(self, session):
        self.session = session

    def __call__(self):
        return self

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *_):
        return False


async def test_apply_creates_partnerships_rows_only_merges_on_a_rerun_and_undoes(db_session, tmp_path):
    from gtm.tools import apply_partner_import as tool

    admin, ae, _sdr = await _team(db_session)
    existing = await make_account(db_session, name="Kantata Inc", domain="kantata.example")
    await db_session.execute(text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, tier, partner_types, platforms, created_at, updated_at) VALUES (gen_random_uuid(), :c, 'partner', :ae, 'B', '[]', '[]', now(), now())"), {"c": existing, "ae": ae})
    await db_session.commit()
    sheets = dict([
        _tab("Partners", {"domain": "northwind.example", "name": "Northwind", "owner": "Shahrukh Ae", "sdr": "Shahrukh Ae", "partner_types": "GSI (global SI)", "motion": "M3 SI Partner Suite", "notes": "Met at an event"},
             {"domain": "kantata.example", "name": "Kantata", "owner": "Shahrukh Ae", "tier": "A", "motion": "Implementation Studio"}),
        _tab("Contacts", {"domain": "northwind.example", "first_name": "Dana", "last_name": "Lee", "title": "VP Partnerships", "email": "dana@northwind.example"}),
        _tab("Deals", {"domain": "northwind.example", "deal_name": "Northwind - Pilot", "stage": "Pilot scoping", "owner": "Shahrukh Ae", "value": "12,000", "next_step": "Send scope", "next_step_due": "2026-11-20", "stage_note": "Agreed a 14-day trial on demo data"}),
        _tab("Activities", {"domain": "northwind.example", "deal_name": "Northwind - Pilot", "date": "2026-11-01", "type": "Document shared", "summary": "Shared the scope document"}),
    ])
    sheet = tmp_path / "s.xlsx"
    sheet.write_bytes(_book(**sheets))
    async def snapshot():
        out = []
        for q in ("SELECT count(*) FROM companies", "SELECT count(*) FROM company_workspace", "SELECT count(*) FROM deals", "SELECT count(*) FROM contacts", "SELECT count(*) FROM activities WHERE source = 'import'"):
            out.append((await db_session.execute(text(q))).scalar_one())
        return tuple(out)

    before = await snapshot()
    journal = tmp_path / "j.jsonl"
    await tool.run(sheet, "rakesh@beacon.li", tmp_path / "r.xlsx", False, None, factory=_Shared(db_session))
    assert await snapshot() == before and (tmp_path / "r.xlsx").exists()

    await tool.run(sheet, "rakesh@beacon.li", None, True, journal, factory=_Shared(db_session))
    after = await snapshot()
    assert after == (before[0] + 1, before[1] + 1, before[2] + 1, before[3] + 1, before[4] + 1)
    deal = (await db_session.execute(text("SELECT workspace, stage, value, assigned_to_id FROM deals WHERE name = 'Northwind - Pilot'"))).one()
    assert deal.workspace == "partner" and deal.stage == "p_pilot_scoping" and float(deal.value) == 12000 and str(deal.assigned_to_id) == str(ae)
    row = (await db_session.execute(text("SELECT w.partner_types, w.motion, w.tier FROM company_workspace w JOIN companies c ON c.id = w.company_id WHERE c.domain = 'kantata.example'"))).one()
    assert row.tier == "B" and row.motion == "Implementation Studio"  # tier kept, the empty motion filled
    notes = (await db_session.execute(text("SELECT w.partner_types FROM company_workspace w JOIN companies c ON c.id = w.company_id WHERE c.domain = 'northwind.example'"))).scalar_one()
    assert notes == ["GSI"]

    await tool.run(sheet, "rakesh@beacon.li", None, True, tmp_path / "j2.jsonl", factory=_Shared(db_session))
    assert await snapshot() == after  # a re-run changes nothing

    await tool.undo(journal, "rakesh@beacon.li", factory=_Shared(db_session))
    assert (await db_session.execute(text("SELECT count(*) FROM deals WHERE name = 'Northwind - Pilot' AND deleted_at IS NULL"))).scalar_one() == 0
    assert (await db_session.execute(text("SELECT count(*) FROM contacts WHERE email = 'dana@northwind.example'"))).scalar_one() == 0
    assert (await db_session.execute(text("SELECT w.motion FROM company_workspace w JOIN companies c ON c.id = w.company_id WHERE c.domain = 'kantata.example'"))).scalar_one() is None


async def test_the_dry_run_lists_an_open_partner_deal_as_a_one_deal_per_account_clash_but_not_a_closed_one_or_a_sales_deal(api, db_session):
    admin, ae, _sdr = await _team(db_session)
    rows = []
    for name, domain in (("Openco", "openco.example"), ("Lostco", "lostco.example"), ("Salesco", "salesco2.example")):
        partner = await make_account(db_session, name=name, domain=domain)
        await db_session.execute(text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, tier, partner_types, platforms, created_at, updated_at) VALUES (gen_random_uuid(), :c, 'partner', :ae, 'B', '[]', '[]', now(), now())"), {"c": partner, "ae": ae})
        rows.append((partner, name, domain))
    await make_deal(db_session, rows[0][0], name="Openco - Partnership", stage="p_identified", assigned_to_id=ae, workspace="partner")
    await make_deal(db_session, rows[1][0], name="Lostco - Partnership", stage="p_lost", assigned_to_id=ae, workspace="partner")
    await make_deal(db_session, rows[2][0], name="Salesco - Beacon", stage="demo_done", assigned_to_id=ae)
    sheets = dict([_tab("Partners", *({"domain": domain, "name": name, "owner": "Shahrukh Ae"} for _, name, domain in rows)),
                   _tab("Deals", *({"domain": domain, "deal_name": f"{name} - New", "stage": "Identified", "owner": "Shahrukh Ae"} for _, name, domain in rows))])
    got = (await _post(api, admin, _book(**sheets))).json()
    clashes = {m["what"].split(" (")[0] for m in got["merges"] if m["tab"] == "Deals" and "one deal per account" in m["basis"]}
    assert clashes == {"Openco - New"}
