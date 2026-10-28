"""A prospect's history merges audit_log with main's activity log (contact_audit_log), counting each change once.

The classic writes here go through main's real code: its mapper events on the classic Contact model,
ContactRepository.delete_many, and the actor binding get_current_user does for both logs.
"""
from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import select, text

from app.database import AUDIT_ACTOR, bind_audit_actor
from app.models.contact import Contact
from app.repositories.contact import ContactRepository
from app.services import contact_audit  # registers main's mapper events on the classic Contact
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

BACKFILL = 'Added by Sipra Palta (uploaded the batch file "accounts_sg.csv" this account came in with)'


@asynccontextmanager
async def classic_request(session, user_id, name, method, path):
    """What get_current_user does for a signed-in classic request, after the request's first query."""
    await session.execute(select(1))
    await bind_audit_actor(session, user_id)
    token = contact_audit.audit_actor_var.set((user_id, name, contact_audit.via_from_path(method, path)))
    try:
        yield
    finally:
        contact_audit.audit_actor_var.reset(token)
        session.info.pop(AUDIT_ACTOR, None)


async def log_row(session, prospect, **row):
    """A row of main's activity log, as migration 154's backfill or main's classic code wrote it."""
    values = {"id": uuid.uuid4(), "contact_id": prospect, "contact_name": "Pat Lee", "actor_id": None, "actor_name": None, "via": "app", **row}
    values["changes"] = json.dumps(row["changes"]) if row.get("changes") else None
    await session.execute(
        text(
            "INSERT INTO contact_audit_log (id, contact_id, contact_name, actor_id, actor_name, action, summary, changes, via, created_at) "
            "VALUES (:id, :contact_id, :contact_name, :actor_id, :actor_name, :action, :summary, CAST(:changes AS jsonb), :via, :created_at)"
        ),
        values,
    )


async def history(api, prospect, user, role):
    response = await api.get(f"/api/v2/prospects/{prospect}/history", headers=bearer(token_for(user, role)))
    assert response.status_code == 200, response.text
    return response.json()


async def test_history_merges_both_logs_and_counts_each_change_once(api, db_session):
    admin = await make_user(db_session, role="admin", name="Ada Admin")
    sam = await make_user(db_session, role="sdr", name="Sam Sdr")
    rae = await make_user(db_session, role="sdr", name="Rae Rep")
    account = await make_account(db_session, name="Acme")
    prospect = await make_prospect(db_session, account, title="CTO", sdr_id=sam, created_at=datetime(2026, 4, 1, 9))
    # It predates the trigger, so audit_log never saw it added.
    await db_session.execute(text("DELETE FROM audit_log WHERE row_id = :id"), {"id": prospect})
    # Main's log: the backfilled add, a classic change from before the trigger, and a note.
    await log_row(db_session, prospect, action="added", actor_name="Sipra Palta", summary=BACKFILL, via="backfill", created_at=datetime(2026, 4, 1, 9))
    await log_row(
        db_session, prospect, action="edited", actor_id=sam, actor_name="Sam Sdr", via="bulk", summary="Job title: VP → CTO",
        changes=[{"field": "title", "label": "Job title", "from": "VP", "to": "CTO"}], created_at=datetime(2026, 5, 1, 9),
    )  # fmt: skip
    await log_row(db_session, prospect, action="note", actor_id=admin, actor_name="Ada Admin", summary="Met at the Austin event", created_at=datetime(2026, 5, 2, 9))
    await db_session.commit()

    # An edit in the rebuilt screens (audit_log only), then a bulk SDR change through classic code (both logs).
    saved = await api.patch(f"/api/v2/prospects/{prospect}", json={"version": 1, "title": "Head of PS"}, headers=bearer(token_for(admin, "admin")))
    assert saved.status_code == 200, saved.text
    async with classic_request(db_session, admin, "Ada Admin", "POST", "/api/v1/contacts/bulk-assign"):
        contact = await db_session.get(Contact, prospect)
        contact.sdr_id = rae
        await db_session.commit()
    both = "SELECT (SELECT count(*) FROM contact_audit_log WHERE contact_id = :id AND action = 'assigned') + (SELECT count(*) FROM audit_log WHERE row_id = :id AND changes ? 'sdr_id')"
    assert await db_session.scalar(text(both), {"id": prospect}) == 2

    entries = await history(api, prospect, sam, "sdr")

    assert len(entries) == 5, entries
    created = entries[-1]
    assert created["kind"] == "created" and created["occurred_at"].startswith("2026-04-01T09:00")
    assert (created["actor"], created["actor_name"], created["via"]) == (None, "Sipra Palta", "backfill")
    assert created["note"] == 'Going by who uploaded the batch file "accounts_sg.csv" this account came in with.'
    (moved,) = [e for e in entries if "sdr_id" in e["changes"]]
    assert moved["changes"]["sdr_id"] == {"from": "Sam Sdr", "to": "Rae Rep"}
    assert (moved["actor"]["name"], moved["via"]) == ("Ada Admin", "bulk")
    (edited,) = [e for e in entries if e["changes"].get("title", {}).get("to") == "Head of PS"]
    assert (edited["actor"]["name"], edited["via"]) == ("Ada Admin", None)
    (earlier,) = [e for e in entries if e["changes"].get("title", {}).get("to") == "CTO"]
    assert (earlier["actor"]["name"], earlier["via"], earlier["occurred_at"][:10]) == ("Sam Sdr", "bulk", "2026-05-01")
    (note,) = [e for e in entries if e["kind"] == "note"]
    assert (note["note"], note["actor"]["name"]) == ("Met at the Austin event", "Ada Admin")


async def test_a_classic_add_is_one_entry_naming_who_added_it_and_how(api, db_session):
    uma = await make_user(db_session, role="sdr", name="Uma Uploader")
    account = await make_account(db_session)
    await db_session.commit()
    async with classic_request(db_session, uma, "Uma Uploader", "POST", "/api/v1/contacts/import-csv"):
        contact = Contact(first_name="Ivy", last_name="Imported", company_id=account, email=f"ivy-{uuid.uuid4().hex[:6]}@acme.example")
        db_session.add(contact)
        await db_session.commit()

    entries = await history(api, contact.id, uma, "sdr")

    assert [(e["kind"], e["actor"]["name"], e["via"]) for e in entries] == [("created", "Uma Uploader", "upload")]


async def test_a_backfilled_add_is_not_repeated_when_audit_log_saw_the_add(api, db_session):
    # Where migration 154 ran after the trigger (a dev database), a prospect has both.
    rep = await make_user(db_session, role="ae", name="Ari Ae")
    account = await make_account(db_session)
    await db_session.execute(text("SELECT set_config('gtm.actor_id', :a, true)"), {"a": str(rep)})
    prospect = await make_prospect(db_session, account)
    await db_session.commit()  # the backfill is a later transaction
    await log_row(db_session, prospect, action="added", actor_name="Batch Person", summary="Added by Batch Person", via="backfill", created_at=utc_now_naive())

    entries = await history(api, prospect, rep, "ae")

    assert [(e["kind"], e["actor"]["name"], e["via"]) for e in entries] == [("created", "Ari Ae", None)]


async def test_deleted_prospects_are_listed_in_the_trash_and_keep_their_history(api, db_session):
    admin = await make_user(db_session, role="admin", name="Ada Admin")
    sam = await make_user(db_session, role="sdr", name="Sam Sdr")
    account = await make_account(db_session, name="Globex")
    gone = await make_prospect(db_session, account, first_name="Gail", last_name="Gone")
    await make_prospect(db_session, account, first_name="Kim", last_name="Kept")
    await db_session.commit()
    async with classic_request(db_session, sam, "Sam Sdr", "POST", "/api/v1/contacts/bulk-delete"):
        assert await ContactRepository(db_session).delete_many([gone]) == 1
    as_admin = bearer(token_for(admin, "admin"))

    listed = (await api.get("/api/v2/prospects/deleted?q=gail glob", headers=as_admin)).json()
    assert [(d["id"], d["name"], d["account_name"], d["actor"]["name"], d["via"]) for d in listed] == [(str(gone), "Gail Gone", "Globex", "Sam Sdr", "bulk")]
    assert (await api.get("/api/v2/prospects/deleted?q=kim", headers=as_admin)).json() == []
    assert (await api.get("/api/v2/prospects/deleted", headers=bearer(token_for(sam, "sdr")))).status_code == 403

    # Its page is gone; from the Trash an admin still reads its history, and the delete (in both logs) is one entry.
    entries = await history(api, gone, admin, "admin")
    assert [e["kind"] for e in entries] == ["deleted", "created"]
    assert (entries[0]["actor"]["name"], entries[0]["via"]) == ("Sam Sdr", "bulk")
    refused = await api.get(f"/api/v2/prospects/{gone}/history", headers=bearer(token_for(sam, "sdr")))
    assert refused.status_code == 404
    assert (await api.get(f"/api/v2/prospects/{uuid.uuid4()}/history", headers=as_admin)).status_code == 404


async def test_creation_and_notes_outlast_the_page_and_bookkeeping_never_fills_it(api, db_session):
    """A busy prospect keeps its creation and notes: 200 call-webhook stamps (a hidden field) take no room,
    and 200 real edits push only other edits off the page."""
    admin = await make_user(db_session, role="admin", name="Ada Admin")
    prospect = await make_prospect(db_session, await make_account(db_session), first_name="Pat", last_name="Lee")
    await log_row(db_session, prospect, action="note", summary="Met at the summit; call after Q4.", created_at=datetime(2026, 9, 1, 9, 0))
    stamp = "UPDATE contacts SET call_last_at = now() + make_interval(secs => :n) WHERE id = :id"
    for n in range(205):
        await db_session.execute(text(stamp), {"n": n, "id": prospect})
    shown = await history(api, prospect, admin, "admin")
    assert [entry["kind"] for entry in shown] == ["created", "note"]

    for n in range(205):
        await db_session.execute(text("UPDATE contacts SET title = :t WHERE id = :id"), {"t": f"Title {n}", "id": prospect})
    shown = await history(api, prospect, admin, "admin")
    kinds = [entry["kind"] for entry in shown]
    assert kinds.count("changed") == 200 and kinds[-2:] == ["created", "note"]
