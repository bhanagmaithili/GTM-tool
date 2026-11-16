# ruff: noqa: F811
"""Event finance approvals, phase 3: the request page (detail, notes, linked documents, corrections), one merged history, and the approval email (OFF).

Nothing real is ever sent here: the delivery tick runs with a fake sender, and most tests only read the queue. With the switch off the queue stays empty."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import func, select, text

from gtm.modules.events import approvals, config, documents
from gtm.modules.events.models import EventApprovalActivityRecord, EventApprovalDecisionRecord, EventApprovalDocumentRecord
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_finance_role import NOW, actor_of, event_with_request, full, person  # noqa: F401  (full is a fixture)

BASE = "/api/v2/events/approvals"


async def sends(session):
    return list((await session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "events.approval").order_by(NotificationSendRecord.created_at, NotificationSendRecord.id))).all())


async def activity(session, row, kind=None):
    query = select(EventApprovalActivityRecord).where(EventApprovalActivityRecord.approval_id == row.id).order_by(EventApprovalActivityRecord.at, EventApprovalActivityRecord.id)
    return [a for a in (await session.scalars(query)).all() if kind is None or a.kind == kind]


async def asker_and_row(session, *, chain=None, role="marketing", name="Mia Marketing"):
    asker = await make_user(session, role=role, name=name)
    event, row = await event_with_request(session, chain=chain, asked_by=asker)
    # The factory's clock is later today than the test's real one, so move the ask a day back: lines written during the test then come after it.
    await session.execute(text("UPDATE event_approval_activity SET at = at - interval '1 day'"))
    await session.execute(text("UPDATE event_approvals SET created_at = created_at - interval '1 day'"))
    await session.commit()
    await session.refresh(row)
    return asker, event, row


async def bare_event(session, asker):
    """An event with no approval request on it yet."""
    from datetime import date

    from gtm.modules.events import service
    from gtm.modules.events.schemas import EventCreate

    return await service.create(session, asker, EventCreate(name="Example Summit", organiser="Example Organiser", city="London", date_start=date(2026, 12, 1), date_end=date(2026, 12, 3), currency="USD"), NOW, sweep=False)


# ---- the request page ----

async def test_the_request_detail_has_everything_the_page_needs(full, db_session):
    finance, ftoken = await person(db_session, "finance", "Fin")
    asker, event, row = await asker_and_row(db_session, chain=[finance])
    other = await documents.link(db_session, event.id, kind="agreement", filename="Agreement.pdf", url="https://drive.google.com/file/d/def/view", drive_file_id=None, content_type=None, user_id=asker, by_name="Mia", now=NOW)
    await db_session.commit()
    body = (await full.get(f"{BASE}/{row.id}", headers=ftoken)).json()
    assert body["id"] == str(row.id) and body["event"]["name"] == "Example Summit" and body["kind"] == "finance" and body["status"] == "waiting"
    assert (body["purpose"], body["amount_cents"], body["currency"]) == ("Sponsorship package", 3_350_000, "USD")
    assert (body["vendor"], body["vendor_is_default"]) == ("Example Organiser", True)  # empty on the request: the event's organiser
    assert body["requested_by"]["name"] == "Mia Marketing" and [p["id"] for p in body["still_needed"]] == [str(finance)] and body["can_decide"] is True
    assert body["linked_documents"] == [] and {d["filename"] for d in body["available_documents"]} == {"Quote.pdf", "Agreement.pdf"}
    assert (body["can_note"], body["can_link"], body["can_edit"]) == (True, False, False)  # finance reads and notes only
    assert [h["kind"] for h in body["history"]] == ["ask"] and body["history"][0]["by"]["name"] == "Mia Marketing" and body["history"][0]["at"]
    assert other.id


async def test_a_vendor_on_the_ask_is_kept_and_the_ask_is_the_first_history_line(full, db_session):
    admin, token = await person(db_session, "admin")
    event, _ = await event_with_request(db_session, asked_by=admin)
    made = await full.post(f"/api/v2/events/{event.id}/approvals", json={"kind": "expense", "amount_cents": 50_000, "currency": "gbp", "description": "AV hire", "vendor": "Acme AV Ltd"}, headers=token)
    assert made.status_code == 201, made.text
    row = next(a for a in made.json()["approvals"] if a["kind"] == "expense")
    assert row["vendor"] == "Acme AV Ltd"
    page = (await full.get(f"{BASE}/{row['id']}", headers=token)).json()
    assert (page["vendor"], page["vendor_is_default"], page["currency"]) == ("Acme AV Ltd", False, "GBP")
    assert [(h["kind"], h["text"]) for h in page["history"]] == [("ask", "AV hire")]
    stored = await activity(db_session, await db_session.get(approvals.EventApprovalRecord, uuid.UUID(row["id"])), "ask")
    assert len(stored) == 1 and stored[0].by_id == admin and stored[0].workspace == "sales"


async def test_a_note_a_comment_a_document_and_a_change_each_add_one_history_line_with_who_and_when(full, db_session):
    asker, event, row = await asker_and_row(db_session)
    token = (await person(db_session, "marketing"))[1]
    from tests.gtm.factories import bearer, token_for

    mine = bearer(token_for(asker, "marketing"))
    quote = (await documents.listing(db_session, event.id))[0]
    assert (await full.post(f"{BASE}/{row.id}/notes", json={"text": "Quote attached"}, headers=mine)).status_code == 200
    assert (await full.post(f"/api/v2/events/approvals/{row.id}/comment", json={"text": "Is VAT included?"}, headers=mine)).status_code == 200
    assert (await full.post(f"{BASE}/{row.id}/documents", json={"document_id": str(quote.id)}, headers=mine)).status_code == 200
    changed = await full.patch(f"{BASE}/{row.id}", json={"amount_cents": 4_000_000}, headers=mine)
    assert changed.status_code == 200, changed.text
    page = changed.json()
    assert [h["kind"] for h in page["history"]] == ["ask", "note", "comment", "document", "change"]
    assert all(h["by"]["name"] == "Mia Marketing" and h["at"] for h in page["history"])
    assert page["history"][3]["text"] == "Quote.pdf" and page["history"][4]["text"] == "Amount: 33,500.00 USD -> 40,000.00 USD"
    assert [d["filename"] for d in page["linked_documents"]] == ["Quote.pdf"] and page["available_documents"] == []
    assert page["status"] == "waiting" and page["amount_cents"] == 4_000_000  # a note and a comment never change the status
    kinds = [a.kind for a in await activity(db_session, row)]
    assert kinds == ["ask", "note", "document", "change"]  # the comment stays where phase 1 put it, in the decisions table
    assert (await db_session.scalar(select(func.count()).select_from(EventApprovalDecisionRecord).where(EventApprovalDecisionRecord.approval_id == row.id, EventApprovalDecisionRecord.decision == "comment"))) == 1


async def test_each_changed_field_is_its_own_line_and_an_unchanged_one_adds_nothing(full, db_session):
    asker, _, row = await asker_and_row(db_session)
    from tests.gtm.factories import bearer, token_for

    mine = bearer(token_for(asker, "marketing"))
    page = (await full.patch(f"{BASE}/{row.id}", json={"amount_cents": 3_350_000, "currency": "eur", "vendor": "  Venue Co ", "description": "Sponsorship package"}, headers=mine)).json()
    lines = [h["text"] for h in page["history"] if h["kind"] == "change"]
    assert lines == ["Currency: USD -> EUR", "Vendor: the event organiser -> Venue Co"]
    assert (page["currency"], page["vendor"], page["vendor_is_default"]) == ("EUR", "Venue Co", False)
    cleared = (await full.patch(f"{BASE}/{row.id}", json={"vendor": ""}, headers=mine)).json()
    assert cleared["vendor"] == "Example Organiser" and cleared["vendor_is_default"] is True and cleared["history"][-1]["text"] == "Vendor: Venue Co -> the event organiser"
    assert (await full.patch(f"{BASE}/{row.id}", json={"amount_cents": -5}, headers=mine)).status_code == 422
    assert len(await activity(db_session, row, "change")) == 3


async def test_only_the_requester_or_an_admin_corrects_a_request_and_only_while_it_waits(full, db_session):
    asker, _, row = await asker_and_row(db_session)
    _, other = await person(db_session, "marketing", "Other Marketing")
    _, admin = await person(db_session, "admin")
    _, head = await person(db_session, "marketing_head")
    assert (await full.patch(f"{BASE}/{row.id}", json={"amount_cents": 1}, headers=other)).status_code == 403
    assert (await full.patch(f"{BASE}/{row.id}", json={"amount_cents": 1}, headers=head)).status_code == 403
    assert (await full.patch(f"{BASE}/{row.id}", json={"amount_cents": 1_000}, headers=admin)).status_code == 200
    row.status = "approved"
    await db_session.commit()
    from tests.gtm.factories import bearer, token_for

    assert (await full.patch(f"{BASE}/{row.id}", json={"amount_cents": 2_000}, headers=bearer(token_for(asker, "marketing")))).status_code == 403  # answered: no more changes
    assert (await full.post(f"{BASE}/{row.id}/notes", json={"text": "Thanks"}, headers=other)).status_code == 200  # but a note is fine after the answer


async def test_finance_reads_notes_and_comments_but_cannot_link_or_edit_or_test_the_email(full, db_session):
    finance, token = await person(db_session, "finance", "Fin")
    _, event, row = await asker_and_row(db_session, chain=[finance])
    doc = (await documents.listing(db_session, event.id))[0]
    assert (await full.get(f"{BASE}/{row.id}", headers=token)).status_code == 200
    noted = await full.post(f"{BASE}/{row.id}/notes", json={"text": "Need the W-8 first"}, headers=token)
    assert noted.status_code == 200 and noted.json()["history"][-1]["by"]["name"] == "Fin"
    assert (await full.post(f"/api/v2/events/finance/approvals/{row.id}/comment", json={"text": "Also ok on my side"}, headers=token)).status_code == 200
    for method, path, body in (("POST", f"{BASE}/{row.id}/documents", {"document_id": str(doc.id)}), ("PATCH", f"{BASE}/{row.id}", {"amount_cents": 1}), ("POST", f"{BASE}/email-test", None)):
        response = await full.request(method, path, json=body, headers=token)
        assert response.status_code == 403 and "Finance accounts only use the approval pages." in response.text, (method, path, response.status_code)  # not on the allow-list
    assert await activity(db_session, row, "document") == [] and await activity(db_session, row, "change") == []


async def test_a_reader_without_the_right_to_link_is_refused_by_the_rule_itself(full, db_session):
    from gtm.modules.events import approval_request
    from gtm.platform.errors import Forbidden

    finance, _ = await person(db_session, "finance")
    _, event, row = await asker_and_row(db_session, chain=[finance])
    doc = (await documents.listing(db_session, event.id))[0]
    try:
        await approval_request.link_document(db_session, row.id, await actor_of(db_session, finance, "finance"), document_id=doc.id, filename=None, url=None, kind=None, now=NOW)
    except Forbidden:
        pass
    else:
        raise AssertionError("finance linked a document")
    assert not approval_request.may_edit(row, await actor_of(db_session, finance, "finance"))


async def test_linking_rules_the_events_own_documents_https_only_and_no_double_links(full, db_session):
    asker, event, row = await asker_and_row(db_session)
    from tests.gtm.factories import bearer, token_for

    mine = bearer(token_for(asker, "marketing"))
    quote = (await documents.listing(db_session, event.id))[0]
    other_event, _ = await event_with_request(db_session, name="Another Event")
    elsewhere = (await documents.listing(db_session, other_event.id))[0]
    assert (await full.post(f"{BASE}/{row.id}/documents", json={"document_id": str(quote.id)}, headers=mine)).status_code == 200
    assert (await full.post(f"{BASE}/{row.id}/documents", json={"document_id": str(quote.id)}, headers=mine)).status_code == 422  # already linked
    assert (await full.post(f"{BASE}/{row.id}/documents", json={"document_id": str(elsewhere.id)}, headers=mine)).status_code == 404  # another event's
    assert (await full.post(f"{BASE}/{row.id}/documents", json={}, headers=mine)).status_code == 422
    assert (await full.post(f"{BASE}/{row.id}/documents", json={"document_id": str(quote.id), "filename": "x", "url": "https://x.test", "kind": "quote"}, headers=mine)).status_code == 422
    assert (await full.post(f"{BASE}/{row.id}/documents", json={"filename": "Insurance.pdf", "url": "http://insecure.test/x", "kind": "insurance"}, headers=mine)).status_code == 422
    made = await full.post(f"{BASE}/{row.id}/documents", json={"filename": "Insurance.pdf", "url": "https://drive.google.com/file/d/ins/view", "kind": "insurance"}, headers=mine)
    assert made.status_code == 200, made.text
    assert {d["filename"] for d in made.json()["linked_documents"]} == {"Quote.pdf", "Insurance.pdf"}
    assert "Insurance.pdf" in {d.filename for d in await documents.listing(db_session, event.id)}  # it is now one of the event's documents too
    link = (await db_session.scalars(select(EventApprovalDocumentRecord))).first()
    assert link.workspace == "sales" and link.linked_by_id == asker


async def test_the_history_merges_phase_1_comments_answers_and_new_lines_in_time_order(full, db_session):
    first, ftoken = await person(db_session, "admin", "Satish Finance")
    _, event, row = await asker_and_row(db_session, chain=[first])
    # An old phase 1 comment (decisions table) before the ask's own activity line was ever written, a note, then an answer.
    start = NOW - timedelta(days=1)
    db_session.add(EventApprovalDecisionRecord(id=uuid.uuid4(), approval_id=row.id, step=0, decided_by_id=first, decision="comment", reason="Old comment", decided_at=start + timedelta(minutes=1), workspace="sales"))
    for minutes, kind, words in ((2, "note", "A later note"), (4, "change", "Vendor: the event organiser -> Acme")):
        db_session.add(EventApprovalActivityRecord(id=uuid.uuid4(), approval_id=row.id, event_id=event.id, kind=kind, text=words, by_id=first, at=start + timedelta(minutes=minutes), workspace="sales"))
    await db_session.commit()
    assert (await full.post(f"/api/v2/events/finance/approvals/{row.id}/decide", json={"decision": "approve"}, headers=ftoken)).status_code == 200
    page = (await full.get(f"{BASE}/{row.id}", headers=ftoken)).json()
    kinds = [(h["kind"], h["text"], h["decision"]) for h in page["history"]]
    assert kinds[0][0] == "ask" and kinds[1:4] == [("comment", "Old comment", None), ("note", "A later note", None), ("change", "Vendor: the event organiser -> Acme", None)] and kinds[4][0] == "decision" and kinds[4][2] == "approve"
    times = [h["at"] for h in page["history"]]
    assert times == sorted(times)


async def test_an_old_request_with_no_ask_line_still_shows_who_asked_and_when(full, db_session):
    asker, _, row = await asker_and_row(db_session)
    await db_session.execute(text("DELETE FROM event_approval_activity WHERE approval_id = :id"), {"id": row.id})
    await db_session.commit()
    _, token = await person(db_session, "admin")
    page = (await full.get(f"{BASE}/{row.id}", headers=token)).json()
    assert [(h["kind"], h["by"]["name"]) for h in page["history"]] == [("ask", "Mia Marketing")]


async def test_the_page_is_for_the_roles_that_read_the_approvals_page(full, db_session):
    _, event, row = await asker_and_row(db_session)
    for role, code in (("sdr", 403), ("ae", 403), ("marketing", 200), ("marketing_head", 200), ("admin", 200)):
        _, token = await person(db_session, role)
        assert (await full.get(f"{BASE}/{row.id}", headers=token)).status_code == code, role
        assert (await full.post(f"{BASE}/{row.id}/notes", json={"text": "hi"}, headers=token)).status_code == code, role
    _, token = await person(db_session, "admin")
    assert (await full.get(f"{BASE}/{ZERO_ID}", headers=token)).status_code == 404
    assert (await full.post(f"{BASE}/{row.id}/notes", json={"text": "   "}, headers=token)).status_code == 422


ZERO_ID = "00000000-0000-0000-0000-000000000001"


# ---- settings ----

async def test_the_two_email_settings_default_off_and_empty_and_only_set_up_people_change_them(full, db_session):
    _, admin = await person(db_session, "admin")
    _, marketing = await person(db_session, "marketing")
    start = (await full.get("/api/v2/events/config", headers=admin)).json()
    assert (start["approval_email_enabled"], start["approval_email_cc"]) == (False, [])
    raghav = await make_user(db_session, role="marketing_head", name="Raghav")
    assert (await full.put("/api/v2/events/config", json={"approval_email_enabled": True}, headers=marketing)).status_code == 403
    assert (await full.put("/api/v2/events/config", json={"approval_email_cc": [str(uuid.uuid4())]}, headers=admin)).status_code == 422  # not a teammate
    saved = (await full.put("/api/v2/events/config", json={"approval_email_enabled": True, "approval_email_cc": [str(raghav)]}, headers=admin)).json()
    assert saved["approval_email_enabled"] is True and saved["approval_email_cc"] == [str(raghav)]
    again = (await full.put("/api/v2/events/config", json={"tasks_enabled": False}, headers=admin)).json()  # another change leaves them alone
    assert again["approval_email_enabled"] is True and again["approval_email_cc"] == [str(raghav)]


# ---- the email ----

async def two_approvers(db_session, *, cc=True, enabled=True):
    satish = await make_user(db_session, role="finance", name="Satish", email="satish@beacon.test")
    rakesh = await make_user(db_session, role="ceo", name="Rakesh", email="rakesh@beacon.test")
    raghav = await make_user(db_session, role="marketing_head", name="Raghav", email="raghav@beacon.test")
    await config.save(db_session, rakesh, approval_chain={"finance": [{"user_id": str(satish)}, {"user_id": str(rakesh)}]}, approval_mode={"finance": "all"}, tasks_enabled=None, now=NOW, approval_email_enabled=enabled, approval_email_cc=[raghav] if cc else [])
    return satish, rakesh, raghav


async def test_with_the_switch_off_nothing_is_queued_and_no_email_line_is_written(full, db_session):
    satish, rakesh, _ = await two_approvers(db_session, enabled=False)
    asker = await make_user(db_session, role="marketing", name="Mia")
    event = await bare_event(db_session, asker)
    from tests.gtm.factories import bearer, token_for

    mine = bearer(token_for(asker, "marketing"))
    made = await full.post(f"/api/v2/events/{event.id}/approvals", json={"kind": "finance", "amount_cents": 100, "description": "Booth"}, headers=mine)
    assert made.status_code == 201, made.text
    row = next(a for a in made.json()["approvals"] if a["description"] == "Booth")
    assert row["waiting_on"]
    await full.post(f"{BASE}/{row['id']}/notes", json={"text": "n"}, headers=mine)
    await full.post(f"/api/v2/events/approvals/{row['id']}/comment", json={"text": "c"}, headers=mine)
    await full.post(f"{BASE}/{row['id']}/documents", json={"filename": "F.pdf", "url": "https://d.test/f", "kind": "quote"}, headers=mine)
    await full.patch(f"{BASE}/{row['id']}", json={"amount_cents": 200}, headers=mine)
    assert await sends(db_session) == []
    assert (await db_session.scalar(select(func.count()).select_from(NotificationSendRecord))) == 0
    assert (await db_session.scalar(select(func.count()).select_from(EventApprovalActivityRecord).where(EventApprovalActivityRecord.kind == "email"))) == 0
    assert (await config.get(db_session))["approval_email_enabled"] is False and satish and rakesh


async def test_with_the_switch_on_the_ask_and_each_later_write_queue_one_email_per_approver_and_cc(full, db_session):
    satish, rakesh, raghav = await two_approvers(db_session)
    asker = await make_user(db_session, role="marketing", name="Mia")
    event = await bare_event(db_session, asker)
    from tests.gtm.factories import bearer, token_for

    mine = bearer(token_for(asker, "marketing"))
    made = await full.post(f"/api/v2/events/{event.id}/approvals", json={"kind": "finance", "amount_cents": 3_350_000, "currency": "usd", "description": "Sponsorship package", "note": "Quote attached", "vendor": "Example Organiser"}, headers=mine)
    row = next(a for a in made.json()["approvals"] if a["description"] == "Sponsorship package")
    first = await sends(db_session)
    assert sorted(r.recipients[0] for r in first) == ["raghav@beacon.test", "rakesh@beacon.test", "satish@beacon.test"] and all(len(r.recipients) == 1 and r.channel == "email" and r.status == "pending" and not r.is_test for r in first)
    mail = first[0]
    assert mail.subject == f"Approval needed: Example Summit, 33,500 USD [Approval #{row['id'][:8]}]" and f"Reference: [Approval #{row['id'][:8]}]" in mail.body
    page = f"/approvals/{row['id']}"
    assert page in mail.body and page in mail.html and "Open the request" in mail.html
    for words in ("Mia asked for approval", "Sponsorship package", "33,500 USD", "Example Organiser", "Quote attached", "Example Summit, 1 Dec 2026"):
        assert words in mail.body, words
    blob = (mail.body + mail.html).lower()
    assert "/decide" not in blob and "token" not in blob and "decision=" not in blob and "mailto" not in blob
    assert not any(word in blob for word in ("payment", "pay now", "invoice", "bank", "iban", "card number"))
    assert "events.approval" == mail.event and mail.payload == {}
    ours = await activity(db_session, await db_session.get(approvals.EventApprovalRecord, uuid.UUID(row["id"])), "email")
    assert len(ours) == 1 and ours[0].text == mail.subject and ours[0].ref["to"] == ["Rakesh", "Satish"] and ours[0].ref["cc"] == ["Raghav"] and ours[0].by_id == asker
    # A later note by Rakesh: the others hear (Satish and the cc), Rakesh does not email himself, and the subject says it is an update.
    rakesh_token = bearer(token_for(rakesh, "ceo"))
    before = len(await sends(db_session))
    assert (await full.post(f"{BASE}/{row['id']}/notes", json={"text": "Which vendor invoice is this?"}, headers=rakesh_token)).status_code == 200
    later = (await sends(db_session))[before:]
    assert sorted(r.recipients[0] for r in later) == ["raghav@beacon.test", "satish@beacon.test"] and later[0].subject.startswith("Update on Example Summit, 33,500 USD [Approval #")
    assert "Rakesh added a note." in later[0].body and "Which vendor invoice is this?" in later[0].body and "Still needed: Satish, Rakesh" in later[0].body
    # Document, comment and change each queue again; a decision does not.
    for call in (("post", f"{BASE}/{row['id']}/documents", {"filename": "Ins.pdf", "url": "https://d.test/i", "kind": "insurance"}, mine), ("post", f"/api/v2/events/approvals/{row['id']}/comment", {"text": "ok"}, mine), ("patch", f"{BASE}/{row['id']}", {"amount_cents": 3_000_000}, mine)):
        count = len(await sends(db_session))
        assert (await getattr(full, call[0])(call[1], json=call[2], headers=call[3])).status_code == 200
        assert len(await sends(db_session)) == count + 3  # asker is not a recipient: Satish, Rakesh and the cc
    count = len(await sends(db_session))
    assert (await full.post(f"/api/v2/events/finance/approvals/{row['id']}/decide", json={"decision": "approve"}, headers=rakesh_token)).status_code == 200
    assert len(await sends(db_session)) == count
    assert (await db_session.scalar(select(func.count()).select_from(EventApprovalActivityRecord).where(EventApprovalActivityRecord.kind == "email"))) == 5


async def test_a_role_step_goes_to_active_people_of_that_role_and_bad_addresses_are_skipped(full, db_session):
    rakesh = await make_user(db_session, role="ceo", name="Rakesh", email="rakesh@beacon.test")
    await make_user(db_session, role="finance", name="Gone", email="gone@beacon.test", is_active=False)
    await make_user(db_session, role="finance", name="No Address", email="not-an-email")
    await make_user(db_session, role="finance", name="Blank", email="  ")
    await make_user(db_session, role="finance", name="Good Finance", email="fin@beacon.test")
    await config.save(db_session, rakesh, approval_chain={"finance": [{"role": "finance"}, {"user_id": str(rakesh)}]}, approval_mode={"finance": "all"}, tasks_enabled=None, now=NOW, approval_email_enabled=True)
    asker = await make_user(db_session, role="marketing", name="Mia")
    event = await bare_event(db_session, asker)
    from tests.gtm.factories import bearer, token_for

    made = await full.post(f"/api/v2/events/{event.id}/approvals", json={"kind": "finance", "amount_cents": 100, "description": "Booth"}, headers=bearer(token_for(asker, "marketing")))
    assert made.status_code == 201, made.text
    assert sorted(r.recipients[0] for r in await sends(db_session)) == ["fin@beacon.test", "rakesh@beacon.test"]


async def test_nobody_named_or_nobody_usable_means_nothing_queued_and_no_email_line(full, db_session):
    admin = await make_user(db_session, role="admin")
    await config.save(db_session, admin, approval_chain=None, tasks_enabled=None, now=NOW, approval_email_enabled=True)  # no approval order saved
    asker = await make_user(db_session, role="marketing", name="Mia")
    event = await bare_event(db_session, asker)
    from tests.gtm.factories import bearer, token_for

    made = await full.post(f"/api/v2/events/{event.id}/approvals", json={"kind": "expense", "amount_cents": 100, "description": "Gifts"}, headers=bearer(token_for(asker, "marketing")))
    assert made.status_code == 201
    assert await sends(db_session) == []
    assert (await db_session.scalar(select(func.count()).select_from(EventApprovalActivityRecord).where(EventApprovalActivityRecord.kind == "email"))) == 0


async def test_a_paused_notifications_switch_still_queues_nothing_to_send_and_adds_no_email_line(full, db_session):
    from gtm.modules.notifications import settings as notification_settings

    satish, rakesh, _ = await two_approvers(db_session)
    (await notification_settings.load(db_session)).paused = True
    asker = await make_user(db_session, role="marketing", name="Mia")
    event = await bare_event(db_session, asker)
    from tests.gtm.factories import bearer, token_for

    made = await full.post(f"/api/v2/events/{event.id}/approvals", json={"kind": "finance", "amount_cents": 100, "description": "Booth"}, headers=bearer(token_for(asker, "marketing")))
    assert made.status_code == 201
    assert all(r.status == "skipped" for r in await sends(db_session))
    assert (await db_session.scalar(select(func.count()).select_from(EventApprovalActivityRecord).where(EventApprovalActivityRecord.kind == "email"))) == 0
    assert satish and rakesh


async def test_the_seeded_rule_is_the_only_mail_path_and_has_known_tokens(db_session):
    from gtm.modules.notifications.render import unknown_tokens
    from gtm.modules.notifications.vocabulary import EVENT_APPROVAL, EVENTS

    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "event_approval_request"))
    assert rule is not None and rule.event == EVENT_APPROVAL and rule.send_email and not rule.chat_space_id and rule.recipients == {"approvers": True, "copied": True}
    assert unknown_tokens(f"{rule.email_subject}\n{rule.email_template}", EVENTS[EVENT_APPROVAL].tokens) == []


# ---- the test send, and a fake sender ----

async def deliver_with_fake_sender(db_session, monkeypatch, *, allow=True):
    """Run the real delivery tick with a fake mail sender that records what it is asked to send. Nothing leaves the test."""
    import app.services.report_delivery as report_delivery
    import app.tasks.notifications as tasks

    calls: list[dict] = []

    async def fake(session, *, recipients, subject, body, html_body=None, from_name=None, **_):
        calls.append({"to": list(recipients), "subject": subject})
        return [{"status": "sent"} for _ in recipients]

    monkeypatch.setattr(report_delivery, "deliver_report", fake)
    monkeypatch.setattr(tasks, "email_allowed_here", lambda address: allow)
    await tasks.deliver_pending(db_session)
    return calls


async def test_the_test_send_goes_to_the_acting_admin_only_even_with_the_switch_off(full, db_session, monkeypatch):
    satish, rakesh, raghav = await two_approvers(db_session, enabled=False)
    admin, token = await person(db_session, "admin", "Annie Admin")
    me = (await full.get("/api/v2/me", headers=token)).json()
    result = await full.post(f"{BASE}/email-test", headers=token)
    assert result.status_code == 200, result.text
    assert result.json()["queued"] == 1 and result.json()["sent_to"] == me["email"]
    queued = await sends(db_session)
    assert len(queued) == 1 and queued[0].is_test and queued[0].recipients == [me["email"].lower()] and queued[0].subject.startswith("[Test] Approval needed:")
    assert "/approvals" in queued[0].body and "/decide" not in queued[0].body
    calls = await deliver_with_fake_sender(db_session, monkeypatch)
    assert calls == [{"to": [me["email"].lower()], "subject": queued[0].subject}]
    assert all(a not in c["to"] for c in calls for a in ("satish@beacon.test", "rakesh@beacon.test", "raghav@beacon.test"))
    assert (await db_session.scalar(select(func.count()).select_from(EventApprovalActivityRecord))) == 0  # a test is not part of any request's history
    for role in ("marketing", "marketing_head", "sdr", "finance"):
        _, other = await person(db_session, role)
        assert (await full.post(f"{BASE}/email-test", headers=other)).status_code == 403, role
    assert len(await sends(db_session)) == 1


async def test_the_delivery_tick_with_the_switch_off_asks_the_sender_for_nothing(full, db_session, monkeypatch):
    await two_approvers(db_session, enabled=False)
    asker = await make_user(db_session, role="marketing", name="Mia")
    event = await bare_event(db_session, asker)
    from tests.gtm.factories import bearer, token_for

    assert (await full.post(f"/api/v2/events/{event.id}/approvals", json={"kind": "finance", "amount_cents": 100, "description": "Booth"}, headers=bearer(token_for(asker, "marketing")))).status_code == 201
    assert await deliver_with_fake_sender(db_session, monkeypatch) == []


async def test_with_the_switch_on_the_fake_sender_is_asked_only_for_the_named_people(full, db_session, monkeypatch):
    await two_approvers(db_session)
    asker = await make_user(db_session, role="marketing", name="Mia", email="mia@beacon.test")
    event = await bare_event(db_session, asker)
    from tests.gtm.factories import bearer, token_for

    assert (await full.post(f"/api/v2/events/{event.id}/approvals", json={"kind": "finance", "amount_cents": 100, "description": "Booth"}, headers=bearer(token_for(asker, "marketing")))).status_code == 201
    calls = await deliver_with_fake_sender(db_session, monkeypatch)
    assert sorted(c["to"][0] for c in calls) == ["raghav@beacon.test", "rakesh@beacon.test", "satish@beacon.test"] and all(len(c["to"]) == 1 for c in calls)
    outside = await deliver_with_fake_sender(db_session, monkeypatch, allow=False)  # outside production the Notifications module refuses addresses that are not allowlisted
    assert outside == []


