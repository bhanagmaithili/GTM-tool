"""Events accounts review (phase A): imported rows wait as pending, only an approver adds or ignores them, and every reader of the list reads approved rows only."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import func, select, text, update

from gtm.modules.alerts.engine import due_alerts
from gtm.modules.events import accounts_fit as fit
from gtm.modules.events import passes_suggest as suggest
from gtm.modules.events.accounts_models import EventAccountRecord, EventAccountReviewRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.identity import CAPABILITIES, resolve_role
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_events_accounts import NOW, make_event, who
from tests.gtm.test_gtm_sequences import CALL, live

ROWS = [{"company": "Acme Corp", "domain": "acme.com"}, {"company": "Globex", "domain": "globex.io"}, {"company": "Nobody Inc", "domain": "nobody.dev"}]


def url(event, tail: str = "") -> str:
    return f"/api/v2/events/{event}/accounts{tail}"


async def staged(api, db_session, rows=None):
    """An admin, an event, Acme (AE Ada, one person) and Globex, with the rows imported (so pending)."""
    admin, token = await who(db_session)
    ada = await make_user(db_session, role="ae", name="Ada")
    acme = await make_account(db_session, name="Acme Corp", domain="acme.com", assigned_to_id=ada)
    globex = await make_account(db_session, name="Globex", domain="globex.io", assigned_to_id=ada)
    person = await make_prospect(db_session, acme, first_name="Pia", title="VP Sales", email="pia@acme.com", phone="+14155550101")
    event = await make_event(db_session)
    done = await api.post(url(event, "/import"), json={"rows": rows or ROWS}, headers=token)
    assert done.status_code == 201, done.text
    by_name = {r.raw_name: r for r in (await db_session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == event))).all()}
    return admin, token, ada, acme, globex, person, event, by_name, done.json()


async def user_with(db_session, role: str, grant: bool = False):
    user = await make_user(db_session, role=role, name=f"{role} person")
    if grant:
        await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'approve_event_accounts', true)"), {"u": user})
        await db_session.commit()
    return user, bearer(token_for(user, role))


async def test_an_import_lands_pending_with_history_and_the_list_and_its_counts_do_not_show_it(api, db_session):
    _, token, _, _, _, _, event, rows, done = await staged(api, db_session)
    assert done["added"] == 3 and done["sent_to_review"] == 3
    assert {r.review_state for r in rows.values()} == {"pending"}
    assert (await db_session.scalar(select(func.count()).select_from(EventAccountReviewRecord).where(EventAccountReviewRecord.state == "pending"))) == 3
    listed = (await api.get(url(event), headers=token)).json()
    assert listed["total"] == 0 and listed["items"] == [] and listed["pending_review"] == 3 and listed["ignored"] == 0 and sum(listed["by_group"].values()) == 0 and listed["unowned"] == 0
    queue = (await api.get(url(event, "/review?state=pending"), headers=token)).json()
    assert len(queue["items"]) == 3 and queue["pending"] == 3 and queue["can_approve"] is True
    preview = (await api.post(url(event, "/import/preview"), json={"rows": [{"company": "Zed", "domain": "zed.dev"}, *ROWS[:1]]}, headers=token)).json()
    assert preview["will_add"] == 1 and preview["will_go_to_review"] == 1 and preview["already_on_event"] == 1  # a waiting row still counts as imported: nothing is imported twice
    assert "waiting for review" in next(line for line in preview["lines"] if line["company"] == "Acme Corp")["note"]


async def test_pending_and_ignored_rows_are_not_started_booked_counted_or_alerted_on(api, db_session):
    admin, token, ada, acme, globex, person, event, rows, _ = await staged(api, db_session)
    sequence = await live(api, token, [CALL])
    for tail in ("/sequences", "/sequences/preview"):
        res = await api.post(f"/api/v2/events/{event}{tail}", json={"sequence_id": sequence, "group": "already_prospected"}, headers=token)
        assert res.status_code == 422 and "No matched accounts" in res.text  # the guard's choose helper sees no approved row
    slot = (await api.post(f"/api/v2/events/{event}/booth", json={"starts_at": (NOW + timedelta(days=11)).isoformat(), "ends_at": (NOW + timedelta(days=11, hours=1)).isoformat()}, headers=token)).json()["items"][0]["id"]
    booked = await api.post(f"/api/v2/events/{event}/booth/{slot}/book", json={"account_id": str(acme)}, headers=token)
    assert booked.status_code == 422 and "waiting for review" in booked.text  # the booth never books a company that is not on the list
    # The unowned alert counts approved rows only (Nobody Inc has no owner).
    await db_session.execute(text("UPDATE events SET beacon_people = ARRAY[CAST(:u AS uuid)]"), {"u": str(ada)})
    await db_session.commit()
    assert (await api.put("/api/v2/alerts/rules/event_accounts_unowned", json={"enabled": True, "settings": {"notify": []}}, headers=token)).status_code == 200
    assert [a for a in await due_alerts(db_session, now=NOW) if a.kind == "event_accounts_unowned"] == []
    # Rank and pass-suggestion payloads: a person at a pending company is not "going".
    other = await make_user(db_session, role="ae", name="Owner")
    ranked = await make_account(db_session, name="Ranked Co", domain="ranked.com", assigned_to_id=other)
    await make_prospect(db_session, ranked, first_name="Rae", email="rae@ranked.com")
    await db_session.execute(text("INSERT INTO event_accounts (id, event_id, account_id, source, review_state) VALUES (:i, :e, :a, 'import', 'pending')"), {"i": uuid.uuid4(), "e": event, "a": ranked})
    await db_session.commit()
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=fit.RANK_SLOT, status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"event_id": str(event)})
    db_session.add(run)
    await db_session.flush()
    assert json.loads((await fit.build_rank(db_session, run, NOW))["data"])["attending_company_ids"] == []
    suggest_run = StudioRunRecord(id=uuid.uuid4(), job_slot=suggest.SLOT, status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"event_id": str(event)})
    assert json.loads((await suggest.build(db_session, suggest_run, NOW))["data"])["accounts"] == []
    # Ignored rows are out of every list too.
    await api.post(url(event, f"/{rows['Acme Corp'].id}/ignore"), json={"comment": "Not this year"}, headers=token)
    listed = (await api.get(url(event), headers=token)).json()
    assert listed["total"] == 0 and listed["ignored"] == 1
    # Once approved, the same readers do see the rows: the alert fires for the unowned one, and the rank and suggestion payloads carry the company.
    await api.post(url(event, f"/{rows['Nobody Inc'].id}/approve"), json={}, headers=token)  # refused: not tied to an account
    await db_session.execute(update(EventAccountRecord).where(EventAccountRecord.event_id == event).values(review_state="approved"))
    await db_session.commit()
    assert json.loads((await fit.build_rank(db_session, run, NOW))["data"])["attending_company_ids"] and set(json.loads((await fit.build_rank(db_session, run, NOW))["data"])["attending_company_ids"]) == {str(acme), str(globex), str(ranked)}
    assert {a["company_id"] for a in json.loads((await suggest.build(db_session, suggest_run, NOW))["data"])["accounts"]} == {str(acme), str(globex), str(ranked)}
    assert len([a for a in await due_alerts(db_session, now=NOW) if a.kind == "event_accounts_unowned"]) == 1
    assert (await api.get(url(event), headers=token)).json()["total"] == 4
    assert person


async def test_approve_moves_a_row_into_the_list_and_into_start(api, db_session):
    _, token, ada, acme, _, person, event, rows, _ = await staged(api, db_session)
    sequence = await live(api, token, [CALL])
    res = await api.post(url(event, f"/{rows['Acme Corp'].id}/approve"), json={"comment": "Good fit"}, headers=token)
    assert res.status_code == 200 and res.json()["review_state"] == "approved"
    listed = (await api.get(url(event), headers=token)).json()
    assert listed["total"] == 1 and listed["pending_review"] == 2 and listed["items"][0]["name"] == "Acme Corp" and listed["items"][0]["review_comment"] == "Good fit"
    group = listed["items"][0]["group"]
    started = await api.post(f"/api/v2/events/{event}/sequences", json={"sequence_id": sequence, "group": group}, headers=token)
    assert started.status_code == 201 and started.json()["people"] == 1
    again = await api.post(url(event, f"/{rows['Acme Corp'].id}/approve"), json={}, headers=token)
    assert again.status_code == 409


async def test_ignore_needs_a_comment_keeps_it_with_who_and_when_and_can_be_reopened(api, db_session):
    admin, token, _, _, _, _, event, rows, _ = await staged(api, db_session)
    row = rows["Globex"]
    assert (await api.post(url(event, f"/{row.id}/ignore"), json={}, headers=token)).status_code == 422
    assert (await api.post(url(event, f"/{row.id}/ignore"), json={"comment": "   "}, headers=token)).status_code == 422
    assert (await api.post(url(event, f"/{row.id}/ignore"), json={"comment": "Competitor"}, headers=token)).status_code == 200
    ignored = (await api.get(url(event, "/review?state=ignored"), headers=token)).json()
    item = ignored["items"][0]
    assert ignored["ignored"] == 1 and item["review_comment"] == "Competitor" and item["reviewed_by"]["id"] == str(admin) and item["reviewed_at"] and item["review_state"] == "ignored"
    assert (await api.post(url(event, f"/{row.id}/approve"), json={}, headers=token)).status_code == 409  # re-open first
    assert (await api.post(url(event, f"/{row.id}/reopen"), json={}, headers=token)).status_code == 422
    assert (await api.post(url(event, f"/{row.id}/reopen"), json={"comment": "Rep asked for it"}, headers=token)).status_code == 200
    await db_session.refresh(row)
    assert row.review_state == "pending" and row.review_comment == "Rep asked for it"
    history = (await api.get(url(event, f"/{row.id}/review/detail"), headers=token)).json()["history"]
    assert [h["state"] for h in history] == ["pending", "ignored", "pending"] and history[1]["comment"] == "Competitor" and history[1]["by"]["id"] == str(admin) and history[1]["at"]


async def test_marketing_marketing_head_and_reps_cannot_decide_but_the_personal_grant_and_admins_can(api, db_session):
    _, token, _, _, _, _, event, rows, _ = await staged(api, db_session)
    row = rows["Acme Corp"]
    for role in ("marketing", "marketing_head", "ae", "sdr"):
        _, headers = await user_with(db_session, role)
        for tail, body in ((f"/{row.id}/approve", {}), (f"/{row.id}/ignore", {"comment": "x"}), (f"/{row.id}/reopen", {"comment": "x"}), ("/review/reopen-all", {"comment": "x"})):
            res = await api.post(url(event, tail), json=body, headers=headers)
            assert res.status_code == 403, (role, tail, res.text)
    _, mkt = await user_with(db_session, "marketing")
    seen = await api.get(url(event, "/review"), headers=mkt)
    assert seen.status_code == 200 and seen.json()["can_approve"] is False and len(seen.json()["items"]) == 3  # marketing sees the queue, read-only
    assert (await api.get(url(event, f"/{row.id}/review/detail"), headers=mkt)).status_code == 200
    _, rep = await user_with(db_session, "ae")
    assert (await api.get(url(event, "/review"), headers=rep)).status_code == 403
    annie, annie_headers = await user_with(db_session, "ae", grant=True)
    assert (await api.post(url(event, f"/{row.id}/approve"), json={}, headers=annie_headers)).status_code == 200
    assert (await api.post(url(event, f"/{rows['Globex'].id}/ignore"), json={"comment": "Out of region"}, headers=annie_headers)).status_code == 200
    assert (await api.post(url(event, "/review/reopen-all"), json={"comment": "x"}, headers=annie_headers)).status_code == 403  # the grant is not admin
    assert (await api.post(url(event, f"/{rows['Globex'].id}/reopen"), json={"comment": "Again"}, headers=token)).status_code == 200  # admin
    assert "approve_event_accounts" in CAPABILITIES and "approve_event_accounts" not in {k for role in ("marketing", "marketing_head", "ae", "sdr") for k in resolve_role(role, None)}


async def test_reopen_all_is_admin_only_flips_only_import_rows_keeps_owners_and_writes_history(api, db_session):
    admin, token, ada, acme, _, _, event, rows, _ = await staged(api, db_session)
    await api.post(url(event, f"/{rows['Acme Corp'].id}/approve"), json={}, headers=token)
    await api.post(url(event, f"/{rows['Globex'].id}/ignore"), json={"comment": "No"}, headers=token)
    swept = await make_account(db_session, name="Swept Co", domain="swept.com", assigned_to_id=ada)
    await insert_row(db_session, "event_accounts", event_id=event, account_id=swept, source="sweep", review_state="approved")
    await db_session.commit()
    before = await db_session.scalar(select(func.count()).select_from(EventAccountRecord))
    history_before = await db_session.scalar(select(func.count()).select_from(EventAccountReviewRecord))
    assert (await api.post(url(event, "/review/reopen-all"), json={}, headers=token)).status_code == 422  # a comment is required
    res = await api.post(url(event, "/review/reopen-all"), json={"comment": "Send London back"}, headers=token)
    assert res.status_code == 200 and res.json()["reopened"] == 2  # Acme (approved) and Globex (ignored); Nobody was already pending
    states = {r.raw_name: (r.review_state, r.owner_ae_id) for r in (await db_session.scalars(select(EventAccountRecord).execution_options(populate_existing=True))).all()}
    assert states["Acme Corp"] == ("pending", ada) and states["Globex"][0] == "pending" and states["Nobody Inc"][0] == "pending"
    swept_row = await db_session.scalar(select(EventAccountRecord).where(EventAccountRecord.account_id == swept).execution_options(populate_existing=True))
    assert swept_row.review_state == "approved"  # a sweep row is not an import row
    assert await db_session.scalar(select(func.count()).select_from(EventAccountRecord)) == before  # no re-import
    assert await db_session.scalar(select(func.count()).select_from(EventAccountReviewRecord)) == history_before + 2
    assert admin


async def test_approve_is_refused_for_a_row_with_no_account(api, db_session):
    _, token, _, _, _, _, event, rows, _ = await staged(api, db_session)
    res = await api.post(url(event, f"/{rows['Nobody Inc'].id}/approve"), json={}, headers=token)
    assert res.status_code == 422 and "Link the account first" in res.text
    detail = (await api.get(url(event, f"/{rows['Nobody Inc'].id}/review/detail"), headers=token)).json()
    assert detail["can_approve_now"] is False and detail["flags"][0]["key"] == "unmatched" and detail["group"] == "new_to_beacon"
    target = await make_account(db_session, name="Nobody Incorporated", domain="nobodyinc.com")
    assert (await api.put(url(event, f"/{rows['Nobody Inc'].id}/match"), json={"account_id": str(target)}, headers=token)).status_code == 204  # linking works while pending
    assert (await api.post(url(event, f"/{rows['Nobody Inc'].id}/approve"), json={}, headers=token)).status_code == 200


async def test_the_reasons_panel_shows_the_real_rule_and_flags_and_writes_nothing(api, db_session):
    admin, token = await who(db_session)
    owner = await make_user(db_session, role="ae", name="Olive")
    customer = await make_account(db_session, name="Cust Co", domain="cust.com", assigned_to_id=owner)
    await make_deal(db_session, customer, name="Cust - Beacon", stage="closed_won", assigned_to_id=owner)
    active = await make_account(db_session, name="Active Co", domain="active.com", assigned_to_id=owner)
    await make_deal(db_session, active, name="Active - Beacon", stage="demo_done", assigned_to_id=owner)
    prospected = await make_account(db_session, name="Prospected Co", domain="prospected.com", assigned_to_id=owner)
    await make_prospect(db_session, prospected, first_name="Pat", email="pat@prospected.com")
    await make_prospect(db_session, prospected, first_name="Dee", last_name="Nc", email="dee@prospected.com", do_not_contact=True)
    await make_prospect(db_session, prospected, first_name="Uli", last_name="Sub", email="uli@prospected.com", sequence_status="unsubscribed")
    fresh = await make_account(db_session, name="Fresh Co", domain="fresh.com", assigned_to_id=owner)
    dnd = await make_account(db_session, name="Dnd Co", domain="dnd.com", assigned_to_id=owner, account_status="dnd")
    partner = await make_account(db_session, name="Partner Co", domain="partner.com")
    await insert_row(db_session, "company_workspace", company_id=partner, workspace="partner", status="prospecting")
    held = await make_account(db_session, name="Held Co", domain="held.com", assigned_to_id=owner)
    await insert_row(db_session, "account_holds", company_id=held, rep_user_id=owner, reason="other", comment="Waiting", created_at=NOW)
    event = await make_event(db_session)
    rows = [{"company": n, "domain": d} for n, d in (("Cust Co", "cust.com"), ("Active Co", "active.com"), ("Prospected Co", "prospected.com"), ("Fresh Co", "fresh.com"), ("Dnd Co", "dnd.com"), ("Partner Co", "partner.com"), ("Held Co", "held.com"), ("Loose", "cust.co"))]
    assert (await api.post(url(event, "/import"), json={"rows": rows}, headers=token)).status_code == 201
    by = {r.raw_name: r.id for r in (await db_session.scalars(select(EventAccountRecord))).all()}
    sequence = await live(api, token, [CALL])
    before = (await db_session.scalar(select(func.count()).select_from(EventAccountReviewRecord)), await db_session.scalar(select(text("count(*)")).select_from(text("enrollments"))))

    async def get(name, extra=""):
        res = await api.get(url(event, f"/{by[name]}/review/detail{extra}"), headers=token)
        assert res.status_code == 200, res.text
        return res.json()

    c = await get("Cust Co")
    assert c["group"] == "existing_customer" and "Closed Won deal Cust - Beacon" in c["rule"] and "Olive" in c["rule"] and c["deal"]["name"] == "Cust - Beacon" and c["account_id"] == str(customer)
    a = await get("Active Co")
    assert a["group"] == "active_deal" and "Active - Beacon" in a["rule"] and "demo_done" in a["rule"] and "Olive" in a["rule"] and "last updated" in a["rule"]
    p = await get("Prospected Co", f"?sequence_id={sequence}")
    assert p["group"] == "already_prospected" and "people" in p["prospected_by"] and p["people"]["total"] == 3 and p["people"]["do_not_contact"] == 1 and p["people"]["unsubscribed"] == 1
    assert p["people"]["will_start"] == 1 and p["people"]["left_out"] == 2 and p["people"]["left_out_reasons"] and any(f["key"] == "people_stopped" for f in p["flags"])
    n = await get("Fresh Co")
    assert n["group"] == "new_to_beacon" and "no people" in n["rule"] and n["flags"] == [] and n["ae"]["name"] == "Olive"
    d = await get("Dnd Co")
    assert {"dnd", "set_aside"} <= {f["key"] for f in d["flags"]}
    pt = await get("Partner Co")
    assert {"partner_only", "no_owner"} <= {f["key"] for f in pt["flags"]}
    h = await get("Held Co")
    assert "hold" in {f["key"] for f in h["flags"]}
    loose = await get("Loose")
    assert loose["flags"][0]["key"] in ("loose_match", "unmatched") and loose["can_approve_now"] is False
    after = (await db_session.scalar(select(func.count()).select_from(EventAccountReviewRecord)), await db_session.scalar(select(text("count(*)")).select_from(text("enrollments"))))
    assert after == before  # reading the reasons writes nothing


async def test_existing_rows_stay_approved_by_the_migration_default(db_session):
    event = await make_event(db_session)
    account = await make_account(db_session, name="Old Co", domain="old.com")
    await insert_row(db_session, "event_accounts", event_id=event, account_id=account, source="import")  # a row written the old way, no review columns
    await db_session.commit()
    row = (await db_session.scalars(select(EventAccountRecord))).one()
    assert row.review_state == "approved" and row.review_comment is None
