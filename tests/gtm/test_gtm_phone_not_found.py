"""Calls with no number (P0, 4 Nov 2026): skipped in the call queue with Re-enrich offered; a number found puts them back,
none found puts them in the Phone number not found queue for admins and the Head of Sales. Nothing is looked up unless a rep clicks."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from gtm.modules.prospecting.models import EnrichmentRun
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

NOW = datetime.now(timezone.utc)


async def _lookups(api, token, *ids) -> dict[str, str]:
    response = await api.post("/api/v2/prospecting/phone-lookups", json={"prospect_ids": [str(i) for i in ids]}, headers=bearer(token))
    assert response.status_code == 200
    return {row["prospect_id"]: row["state"] for row in response.json()}


def _run(prospect, status: str, *, ago: int = 0, by=None) -> EnrichmentRun:
    return EnrichmentRun(prospect_id=prospect, status=status, source="demo", fields_updated=[], requested_by_id=by, created_at=NOW - timedelta(minutes=ago), finished_at=NOW - timedelta(minutes=ago) if status in ("succeeded", "failed") else None)


async def test_a_number_found_puts_them_back_in_the_call_queue(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    account = await make_account(db_session, domain="nonumber.example")
    prospect = await make_prospect(db_session, account, first_name="Ria", last_name="Shah", phone=None, sdr_id=sdr)
    token = token_for(sdr, "sdr")
    assert await _lookups(api, token, prospect) == {str(prospect): "never"}
    # Nothing has been looked up by itself: no run, no credit.
    assert await db_session.scalar(text("SELECT count(*) FROM enrichment_runs WHERE prospect_id = :p"), {"p": prospect}) == 0
    # An admin clicks Re-enrich (the demo source finds a number). The rep can't: looking someone up is for admins (Rakesh, 15 Nov).
    assert (await api.post("/api/v2/prospecting/prospect-enrichment-runs", json={"prospect_ids": [str(prospect)]}, headers=bearer(token))).status_code == 403
    clicked = await api.post("/api/v2/prospecting/prospect-enrichment-runs", json={"prospect_ids": [str(prospect)]}, headers=bearer(token_for(await make_user(db_session, role="admin"), "admin")))
    assert clicked.status_code == 202 and clicked.json()["queued"] == 1
    assert await _lookups(api, token, prospect) == {}  # They have a number: callable again, so the queue takes them back.


async def test_none_found_lands_in_the_queue_for_admins_and_the_head_of_sales(api, db_session):
    sdr = await make_user(db_session, role="sdr", name="Sid Sdr")
    ae = await make_user(db_session, role="ae", name="Ava Ae")
    head = await make_user(db_session, role="sales_head")
    account = await make_account(db_session, name="Nophone Co", domain="nophone.example")
    missing = await make_prospect(db_session, account, first_name="Lena", last_name="Hart", phone=None, sdr_id=sdr, assigned_to_id=ae)
    looking = await make_prospect(db_session, account, first_name="Omar", last_name="Ali", phone=None, sdr_id=sdr)
    failed = await make_prospect(db_session, account, first_name="Kai", last_name="Lo", phone=None, sdr_id=sdr)
    wrong = await make_prospect(db_session, account, first_name="Ivy", last_name="Ng", phone="+15125550100", phone_status="invalid", sdr_id=sdr)
    dnd = await make_prospect(db_session, account, first_name="Dee", last_name="Nd", phone=None, sdr_id=sdr, do_not_contact=True)
    # An earlier lookup found nothing, then a later one found nothing too: the latest counts.
    db_session.add_all([_run(missing, "failed", ago=60), _run(missing, "succeeded", ago=5, by=sdr), _run(looking, "running"), _run(failed, "failed", ago=5), _run(wrong, "succeeded", ago=10), _run(dnd, "succeeded", ago=1)])
    await db_session.flush()

    states = await _lookups(api, token_for(sdr, "sdr"), missing, looking, failed, wrong)
    assert states == {str(missing): "not_found", str(looking): "looking", str(failed): "failed", str(wrong): "not_found"}
    assert (await api.get("/api/v2/prospecting/phone-not-found", headers=bearer(token_for(sdr, "sdr")))).status_code == 403
    rows = (await api.get("/api/v2/prospecting/phone-not-found", headers=bearer(token_for(head, "sales_head")))).json()
    mine = [row for row in rows if row["account"] == "Nophone Co"]
    assert [row["name"] for row in mine] == ["Lena Hart", "Ivy Ng"]  # Newest first; nobody still looking, failed, or do not contact.
    assert (mine[0]["ae"], mine[0]["sdr"], mine[0]["looked_up_by"]) == ("Ava Ae", "Sid Sdr", "Sid Sdr")


async def test_a_number_added_by_hand_takes_them_out_of_the_queue(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    admin = await make_user(db_session, role="admin")
    account = await make_account(db_session, name="Byhand Co", domain="byhand.example")
    prospect = await make_prospect(db_session, account, first_name="Noor", last_name="Das", phone=None, sdr_id=sdr)
    db_session.add(_run(prospect, "succeeded", ago=5))
    await db_session.flush()
    token = token_for(sdr, "sdr")
    assert await _lookups(api, token, prospect) == {str(prospect): "not_found"}
    version = (await api.get(f"/api/v2/prospects/{prospect}", headers=bearer(token))).json()["version"]
    saved = await api.patch(f"/api/v2/prospects/{prospect}", json={"version": version, "phone": "+44 20 7946 0000"}, headers=bearer(token))
    assert saved.status_code == 200, saved.text
    assert await _lookups(api, token, prospect) == {}
    rows = (await api.get("/api/v2/prospecting/phone-not-found", headers=bearer(token_for(admin, "admin")))).json()
    assert all(row["account"] != "Byhand Co" for row in rows)
