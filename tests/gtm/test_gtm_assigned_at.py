"""Assigned date on the Accounts and Prospects lists (feedback item 1, 24 Nov 2026): when the current AE or SDR was set, a rolling 7/30/90 day filter, and the migration's backfill.

No test reads the clock: the window's cut-off comes from a fixed ``now`` (assigned_window.assigned_cutoff), so IST and UTC days cannot change a result.
"""
from __future__ import annotations

import importlib.util
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import text

from gtm.platform import assigned_window
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

NOW = datetime(2026, 11, 24, 3, 30)  # 09:00 IST on the 24th, still the 23rd evening in the US: the window must not care
MIGRATION = Path(__file__).parents[2] / "alembic" / "versions" / "913_assigned_at.py"


def _migration():
    spec = importlib.util.spec_from_file_location("migration_913", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_window_counts_back_from_now_not_from_a_calendar_day():
    assert assigned_window.assigned_cutoff(7, NOW) == datetime(2026, 11, 17, 3, 30)
    assert assigned_window.assigned_cutoff(30, NOW) == datetime(2026, 10, 25, 3, 30)
    assert assigned_window.assigned_cutoff(90, NOW) == datetime(2026, 8, 26, 3, 30)
    assert assigned_window.assigned_cutoff(None, NOW) is None


async def _now_utc(session) -> datetime:
    return await session.scalar(text("SELECT now() AT TIME ZONE 'UTC'"))


async def _stamp(session, table: str, row_id: uuid.UUID):
    return await session.scalar(text(f"SELECT assigned_at FROM {table} WHERE id = :id"), {"id": row_id})


async def test_the_trigger_stamps_a_new_owner_whichever_code_sets_it(db_session):
    ae, sdr = await make_user(db_session, name="Stamp AE"), await make_user(db_session, role="sdr", name="Stamp SDR")
    at_birth = await make_account(db_session, name="Owned At Birth", assigned_to_id=ae)
    nobody = await make_account(db_session, name="Nobody")
    now = await _now_utc(db_session)
    assert await _stamp(db_session, "companies", at_birth) == now
    assert await _stamp(db_session, "companies", nobody) is None

    # Raw SQL, as the jobs and the classic app write: the owner arrives later.
    await db_session.execute(text("UPDATE companies SET sdr_id = :who WHERE id = :id"), {"who": sdr, "id": nobody})
    assert await _stamp(db_session, "companies", nobody) == now

    # Anything else about the row changing leaves the date alone.
    old = datetime(2026, 9, 1, 8, 0)
    await db_session.execute(text("UPDATE companies SET assigned_at = :old WHERE id = :id"), {"old": old, "id": at_birth})
    await db_session.execute(text("UPDATE companies SET industry = 'Software' WHERE id = :id"), {"id": at_birth})
    assert await _stamp(db_session, "companies", at_birth) == old
    # Taking one owner off does not make the other look newly assigned; taking both off clears it.
    await db_session.execute(text("UPDATE companies SET sdr_id = :sdr WHERE id = :id"), {"sdr": sdr, "id": at_birth})
    await db_session.execute(text("UPDATE companies SET assigned_at = :old WHERE id = :id"), {"old": old, "id": at_birth})
    await db_session.execute(text("UPDATE companies SET assigned_to_id = NULL WHERE id = :id"), {"id": at_birth})
    assert await _stamp(db_session, "companies", at_birth) == old
    await db_session.execute(text("UPDATE companies SET sdr_id = NULL WHERE id = :id"), {"id": at_birth})
    assert await _stamp(db_session, "companies", at_birth) is None
    # A different person takes it over: stamped again.
    await db_session.execute(text("UPDATE companies SET assigned_to_id = :ae WHERE id = :id"), {"ae": ae, "id": nobody})
    await db_session.execute(text("UPDATE companies SET assigned_at = :old WHERE id = :id"), {"old": old, "id": nobody})
    await db_session.execute(text("UPDATE companies SET assigned_to_id = :other WHERE id = :id"), {"other": await make_user(db_session, name="Other AE"), "id": nobody})
    assert await _stamp(db_session, "companies", nobody) == now


async def test_prospects_are_stamped_the_same_way(db_session):
    ae = await make_user(db_session, name="Pros AE")
    account = await make_account(db_session, name="Pros Co", assigned_to_id=ae)
    owned = await make_prospect(db_session, account, assigned_to_id=ae)
    free = await make_prospect(db_session, account)
    now = await _now_utc(db_session)
    assert await _stamp(db_session, "contacts", owned) == now
    assert await _stamp(db_session, "contacts", free) is None
    await db_session.execute(text("UPDATE contacts SET sdr_id = :who WHERE id = :id"), {"who": ae, "id": free})
    assert await _stamp(db_session, "contacts", free) == now


async def test_the_backfill_reads_the_latest_owner_change_then_the_sdr_stamp_then_birth(db_session):
    ae = await make_user(db_session, name="Fill AE")
    latest = await make_account(db_session, name="Changed Twice", assigned_to_id=ae)
    removed_later = await make_account(db_session, name="Owner Removed After", assigned_to_id=ae)
    sdr_only = await make_account(db_session, name="Sdr Stamp", sdr_id=ae, sdr_assigned_at=datetime(2026, 7, 1, 9, 0))
    from_birth = await make_account(db_session, name="From Birth", assigned_to_id=ae, created_at=datetime(2026, 6, 1, 9, 0))
    unknown = await make_account(db_session, name="Before Audit", assigned_to_id=ae)
    unowned = await make_account(db_session, name="Unowned")
    everyone = [latest, removed_later, sdr_only, from_birth, unknown, unowned]
    await db_session.execute(text("UPDATE companies SET assigned_at = NULL WHERE id = ANY(:ids)"), {"ids": everyone})
    await db_session.execute(text("DELETE FROM audit_log WHERE row_id = ANY(:ids)"), {"ids": everyone})

    async def audit(row, action, when, **changes):
        await db_session.execute(
            text("INSERT INTO audit_log (table_name, row_id, action, changes, occurred_at) VALUES ('companies', :row, :action, CAST(:changes AS jsonb), :at)"),
            {"row": row, "action": action, "changes": json.dumps(changes) if changes else None, "at": when.replace(tzinfo=UTC)},
        )

    t0, t1, t2 = datetime(2026, 8, 1, 10, 0), datetime(2026, 9, 5, 11, 30), datetime(2026, 10, 9, 7, 15)
    await audit(latest, "insert", t0)
    await audit(latest, "update", t0 + timedelta(days=1), assigned_to_id={"from": None, "to": str(ae)})
    await audit(latest, "update", t1, sdr_id={"from": None, "to": str(ae)})
    await audit(latest, "update", t2, industry={"from": None, "to": "Software"})  # not an owner change
    await audit(removed_later, "update", t1, assigned_to_id={"from": None, "to": str(ae)})
    await audit(removed_later, "update", t2, assigned_to_id={"from": str(ae), "to": None})  # leaving is not an assignment
    await audit(sdr_only, "update", t2, industry={"from": None, "to": "Software"})
    await audit(from_birth, "insert", datetime(2026, 6, 1, 9, 0))
    for statement in _migration().backfill_statements("companies"):
        await db_session.execute(text(statement))

    assert await _stamp(db_session, "companies", latest) == t1
    assert await _stamp(db_session, "companies", removed_later) == t1
    assert await _stamp(db_session, "companies", sdr_only) == datetime(2026, 7, 1, 9, 0)
    assert await _stamp(db_session, "companies", from_birth) == datetime(2026, 6, 1, 9, 0)
    assert await _stamp(db_session, "companies", unknown) is None  # owned before anything recorded it: shown as "Before tracking"
    assert await _stamp(db_session, "companies", unowned) is None


async def _seed(session, monkeypatch):
    """Six accounts at known ages from the fixed NOW, each with an owner, and one prospect each at the same age."""
    monkeypatch.setattr(assigned_window, "utc_now_naive", lambda: NOW)
    admin = await make_user(session, role="admin", name="Window Admin")
    ages = {"three": 3, "twenty": 20, "sixty": 60, "year": 365}
    ids, people = {}, {}
    for key, days in ages.items():
        ids[key] = await make_account(session, name=f"Aged {key}", assigned_to_id=admin)
        await session.execute(text("UPDATE companies SET assigned_at = :at WHERE id = :id"), {"at": NOW - timedelta(days=days), "id": ids[key]})
        people[key] = await make_prospect(session, ids[key], first_name=key.title(), assigned_to_id=admin)
        await session.execute(text("UPDATE contacts SET assigned_at = :at WHERE id = :id"), {"at": NOW - timedelta(days=days), "id": people[key]})
    ids["never"] = await make_account(session, name="Aged never", assigned_to_id=admin)
    await session.execute(text("UPDATE companies SET assigned_at = NULL WHERE id = :id"), {"id": ids["never"]})
    people["never"] = await make_prospect(session, ids["never"], first_name="Never", assigned_to_id=admin)
    await session.execute(text("UPDATE contacts SET assigned_at = NULL WHERE id = :id"), {"id": people["never"]})
    await session.commit()
    return bearer(token_for(admin, "admin")), ids, people


def _keys(found: set[str], by_key: dict[str, uuid.UUID]) -> set[str]:
    return {key for key, value in by_key.items() if str(value) in found}


async def test_accounts_list_shows_the_date_and_filters_by_the_rolling_window(api, db_session, monkeypatch):
    token, ids, _ = await _seed(db_session, monkeypatch)

    async def found(**params):
        response = await api.get("/api/v2/accounts", params={"limit": 50, **params}, headers=token)
        assert response.status_code == 200, response.text
        return _keys({row["id"] for row in response.json()["items"]}, ids), response.json()["items"]

    assert (await found(assigned_within=7))[0] == {"three"}
    assert (await found(assigned_within=30))[0] == {"three", "twenty"}
    assert (await found(assigned_within=90))[0] == {"three", "twenty", "sixty"}
    everyone, items = await found()
    assert everyone == set(ids)  # no window: all of them, dated or not
    dates = {row["name"]: row["assigned_at"] for row in items}
    assert dates["Aged three"].startswith("2026-11-21T03:30:00") and dates["Aged never"] is None
    # The sort puts the most recently assigned first and the undated last.
    ordered = await api.get("/api/v2/accounts", params={"limit": 50, "sort": "assigned_desc"}, headers=token)
    assert [row["name"] for row in ordered.json()["items"]] == ["Aged three", "Aged twenty", "Aged sixty", "Aged year", "Aged never"]
    assert (await api.get("/api/v2/accounts", params={"assigned_within": 14}, headers=token)).status_code == 422


async def test_prospects_list_shows_the_date_and_filters_by_the_rolling_window(api, db_session, monkeypatch):
    token, _, people = await _seed(db_session, monkeypatch)

    async def found(**params):
        response = await api.get("/api/v2/prospects", params={"limit": 50, **params}, headers=token)
        assert response.status_code == 200, response.text
        return _keys({row["id"] for row in response.json()["items"]}, people), response.json()["items"]

    assert (await found(assigned_within=7))[0] == {"three"}
    assert (await found(assigned_within=30))[0] == {"three", "twenty"}
    assert (await found(assigned_within=90))[0] == {"three", "twenty", "sixty"}
    everyone, items = await found(sort="assigned_desc")
    assert everyone == set(people)
    assert [row["name"] for row in items] == ["Three Lee", "Twenty Lee", "Sixty Lee", "Year Lee", "Never Lee"]
    assert items[0]["assigned_at"].startswith("2026-11-21T03:30:00") and items[-1]["assigned_at"] is None


async def test_the_triggers_are_narrow_other_writes_and_other_columns_never_touch_the_date(db_session):
    ae = await make_user(db_session, name="Narrow AE")
    owned = await make_account(db_session, name="Narrow Co", assigned_to_id=ae)
    old = datetime(2026, 9, 1, 8, 0)
    await db_session.execute(text("UPDATE companies SET assigned_at = :old WHERE id = :id"), {"old": old, "id": owned})
    # Setting the owner column to what it already is (a writer that rewrites every column) is not an assignment.
    await db_session.execute(text("UPDATE companies SET assigned_to_id = :ae, name = 'Narrow Co 2' WHERE id = :id"), {"ae": ae, "id": owned})
    assert await _stamp(db_session, "companies", owned) == old
    # An unrelated write to an unowned row leaves it unowned and undated.
    free = await make_account(db_session, name="Free Co")
    await db_session.execute(text("UPDATE companies SET industry = 'Software' WHERE id = :id"), {"id": free})
    assert await _stamp(db_session, "companies", free) is None


async def _partner_row(session, company, **owners) -> uuid.UUID:
    row = uuid.uuid4()
    await session.execute(text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, sdr_id, created_at, updated_at) VALUES (:id, :company, 'partner', :ae, :sdr, now(), now())"), {"id": row, "company": company, "ae": owners.get("ae"), "sdr": owners.get("sdr")})
    return row


async def test_partner_rows_are_stamped_when_their_partner_ae_or_sdr_is_set(db_session):
    ae = await make_user(db_session, name="Partner AE")
    company = await make_account(db_session, name="Partner Stamp Co")
    row = await _partner_row(db_session, company)
    now = await _now_utc(db_session)
    assert await _stamp(db_session, "company_workspace", row) is None
    await db_session.execute(text("UPDATE company_workspace SET ae_id = :ae WHERE id = :id"), {"ae": ae, "id": row})
    assert await _stamp(db_session, "company_workspace", row) == now
    old = datetime(2026, 9, 1, 8, 0)
    await db_session.execute(text("UPDATE company_workspace SET assigned_at = :old WHERE id = :id"), {"old": old, "id": row})
    await db_session.execute(text("UPDATE company_workspace SET tier = 'A' WHERE id = :id"), {"id": row})
    assert await _stamp(db_session, "company_workspace", row) == old
    await db_session.execute(text("UPDATE company_workspace SET ae_id = NULL WHERE id = :id"), {"id": row})
    assert await _stamp(db_session, "company_workspace", row) is None


async def test_the_partner_accounts_list_shows_the_date_and_filters_by_the_rolling_window(api, db_session, monkeypatch):
    monkeypatch.setattr(assigned_window, "utc_now_naive", lambda: NOW)
    partner = await make_user(db_session, role="ae", name="Partner Lister")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": partner})
    ids = {}
    for key, days in {"three": 3, "twenty": 20, "year": 365, "never": None}.items():
        company = await make_account(db_session, name=f"Partner {key}")
        ids[key] = await _partner_row(db_session, company, ae=partner)
        await db_session.execute(text("UPDATE company_workspace SET assigned_at = :at WHERE id = :id"), {"at": None if days is None else NOW - timedelta(days=days), "id": ids[key]})
    await db_session.commit()
    headers = bearer(token_for(partner, "ae"))

    async def listed(**params):
        response = await api.get("/api/v2/partner-accounts", params=params, headers=headers)
        assert response.status_code == 200, response.text
        return [row["name"] for row in response.json()["items"]], response.json()["items"]

    assert (await listed(assigned_within=7))[0] == ["Partner three"]
    assert set((await listed(assigned_within=30))[0]) == {"Partner three", "Partner twenty"}
    names, items = await listed(sort="assigned")
    assert names == ["Partner three", "Partner twenty", "Partner year", "Partner never"]
    assert items[0]["assigned_at"].startswith("2026-11-21T03:30:00") and items[-1]["assigned_at"] is None
