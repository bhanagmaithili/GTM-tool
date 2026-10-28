"""Email from the team's own mailboxes, the only capture path since Zippy CC was retired (2026-10-27).

The capture rules run the legacy sync (app/services/personal_email_sync.py) against a real database;
nothing calls Claude, Google Docs or Gmail. The mailbox views and the never-log list are /api/v2.
"""
from __future__ import annotations

import time
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.clients.gmail_inbox import EmailMessage, GmailInboxClient, bulk_reason
from app.services import personal_email_sync as pes
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for

DATE = "Mon, 26 Oct 2026 10:00:00 +0000"


@pytest.fixture(autouse=True)
def _nothing_paid_or_remote(monkeypatch):
    async def nothing(*args, **kwargs):
        return None

    async def no_docs(body, **kwargs):
        return [], kwargs.get("token_data")

    async def no_tasks(*args, **kwargs):
        return None

    monkeypatch.setattr(pes, "_generate_email_summary", nothing)
    monkeypatch.setattr(pes, "_ai_classify_email", nothing)
    monkeypatch.setattr(pes, "fetch_google_doc_context", no_docs)
    monkeypatch.setattr(pes, "refresh_system_tasks_for_entity", no_tasks)


async def _rep(db_session):
    email = f"rep-{uuid.uuid4().hex[:6]}@beacon.li"
    return await make_user(db_session, role="sdr", email=email), email


async def _sync(db_session, user_id, mailbox, *messages):
    connection = SimpleNamespace(id="c1", email_address=mailbox, token_data={"token": "t"})
    return await pes.process_personal_emails(db_session, list(messages), connection, SimpleNamespace(id=user_id))


def _mail(mid, *, sender, to, subject="Pricing for next quarter", **extra):
    return EmailMessage(message_id=mid, gmail_id=uuid.uuid4().hex[:16], subject=subject, from_addr=sender, to_addrs=list(to),
                        body_text="Could you send over the pricing for next quarter?", date=DATE, **extra)  # fmt: skip


async def _logged(db_session, mid):
    return (await db_session.execute(
        text("SELECT deal_id, contact_id, metadata FROM activities WHERE email_message_id = :m ORDER BY created_at"), {"m": mid}
    )).all()  # fmt: skip


async def _account_with_prospect(db_session, domain):
    account = await make_account(db_session, name=f"Acme {domain}", domain=domain)
    prospect = await make_prospect(db_session, account, email=f"pat@{domain}")
    return account, prospect, f"pat@{domain}"


async def test_a_reply_follows_its_thread_onto_the_deal_the_earlier_email_is_filed_on(db_session):
    rep, mailbox = await _rep(db_session)
    account, prospect, pat = await _account_with_prospect(db_session, "thread.example")
    first, second = await make_deal(db_session, account, name="Pilot"), await make_deal(db_session, account, name="Expansion")
    for deal in (first, second):
        await link_stakeholder(db_session, deal, prospect)
    await add_activity(db_session, type="email", deal_id=second, email_message_id="<out-1@beacon.li>", email_from=mailbox, created_by_id=rep)

    await _sync(db_session, rep, mailbox, _mail("<re-1@thread.example>", sender=pat, to=[mailbox], references=["<out-1@beacon.li>"]))
    await _sync(db_session, rep, mailbox, _mail("<new-1@thread.example>", sender=pat, to=[mailbox], subject="Another question"))

    # On two open deals the thread decides; a new thread stays on the prospect and account.
    assert [row.deal_id for row in await _logged(db_session, "<re-1@thread.example>")] == [second]
    assert [(row.deal_id, row.contact_id) for row in await _logged(db_session, "<new-1@thread.example>")] == [(None, prospect)]


async def test_on_several_deals_the_one_still_open_gets_the_email(db_session):
    rep, mailbox = await _rep(db_session)
    account, prospect, pat = await _account_with_prospect(db_session, "open.example")
    lost, live = await make_deal(db_session, account, name="Old", stage="closed_lost"), await make_deal(db_session, account, name="New")
    for deal in (lost, live):
        await link_stakeholder(db_session, deal, prospect)

    await _sync(db_session, rep, mailbox, _mail("<q-1@open.example>", sender=pat, to=[mailbox]))

    assert [row.deal_id for row in await _logged(db_session, "<q-1@open.example>")] == [live]


async def test_drafts_newsletters_and_never_log_addresses_are_skipped_but_our_own_outreach_is_kept(db_session):
    rep, mailbox = await _rep(db_session)
    other, _ = await _rep(db_session)
    _, _, pat = await _account_with_prospect(db_session, "skip.example")
    _, _, kim = await _account_with_prospect(db_session, "private.example")
    _, _, lee = await _account_with_prospect(db_session, "mine-only.example")
    await insert_row(db_session, "email_never_log", value="private.example", user_id=None, created_at=utc_now_naive())
    await insert_row(db_session, "email_never_log", value="mine-only.example", user_id=other, created_at=utc_now_naive())

    await _sync(
        db_session, rep, mailbox,
        _mail("<draft@beacon.li>", sender=mailbox, to=[pat], labels=["DRAFT"]),
        _mail("<promo@skip.example>", sender=pat, to=[mailbox], labels=["INBOX", "CATEGORY_PROMOTIONS"]),
        _mail("<list@skip.example>", sender=pat, to=[mailbox], bulk_reason="mailing list"),
        _mail("<ours@beacon.li>", sender=mailbox, to=[pat], bulk_reason="mailing list"),
        _mail("<blocked@beacon.li>", sender=mailbox, to=[kim]),
        _mail("<theirs-only@beacon.li>", sender=mailbox, to=[lee]),
    )  # fmt: skip

    logged = {mid for mid in ("<draft@beacon.li>", "<promo@skip.example>", "<list@skip.example>", "<ours@beacon.li>", "<blocked@beacon.li>",
                              "<theirs-only@beacon.li>") if await _logged(db_session, mid)}  # fmt: skip
    # Another rep's own never-log entry doesn't stop this mailbox logging that address.
    assert logged == {"<ours@beacon.li>", "<theirs-only@beacon.li>"}


async def test_an_email_sent_from_the_crm_is_not_logged_a_second_time_by_the_sync(db_session):
    rep, mailbox = await _rep(db_session)
    _, prospect, pat = await _account_with_prospect(db_session, "sent.example")
    sent = _mail("<CAsent@mail.gmail.com>", sender=mailbox, to=[pat])
    crm_row = await add_activity(db_session, type="email", contact_id=prospect, email_message_id=sent.gmail_id, email_from=mailbox, created_by_id=rep,
                                 source="personal_email_sync", external_source="gmail", external_source_id=sent.gmail_id)  # fmt: skip

    await _sync(db_session, rep, mailbox, sent)

    rows = (await db_session.execute(text("SELECT id FROM activities WHERE email_message_id IN (:a, :b)"), {"a": sent.message_id, "b": sent.gmail_id})).all()
    assert [row.id for row in rows] == [crm_row]
    adopted = await db_session.scalar(text("SELECT email_message_id FROM activities WHERE id = :id"), {"id": crm_row})
    assert adopted == "<CAsent@mail.gmail.com>"


async def test_a_prospect_answering_our_email_counts_as_a_reply_and_ends_their_sequence(db_session):
    rep, mailbox = await _rep(db_session)
    _, prospect, pat = await _account_with_prospect(db_session, "reply.example")
    _, bystander, sam = await _account_with_prospect(db_session, "elsewhere.example")
    now = utc_now_naive()
    sequence = await insert_row(db_session, "sequences", name="Cadence", shared=True, owner_id=rep, created_at=now, updated_at=now)
    enrollment = await insert_row(db_session, "enrollments", contact_id=prospect, sequence_id=sequence, enrolled_by=rep, enrolled_at=now, current_step=1, status="active")
    other = await insert_row(db_session, "enrollments", contact_id=bystander, sequence_id=sequence, enrolled_by=rep, enrolled_at=now, current_step=1, status="active")
    await add_activity(db_session, type="email", contact_id=prospect, email_message_id="<step-1@beacon.li>", email_from=mailbox, created_by_id=rep)

    await _sync(
        db_session, rep, mailbox,
        _mail("<answer@reply.example>", sender=pat, to=[mailbox], in_reply_to="<step-1@beacon.li>"),
        # Answering a thread nobody on the team sent isn't a reply to our outreach.
        _mail("<fwd@elsewhere.example>", sender=sam, to=[mailbox], in_reply_to="<someone-else@vendor.example>"),
    )  # fmt: skip

    [answer] = await _logged(db_session, "<answer@reply.example>")
    [forward] = await _logged(db_session, "<fwd@elsewhere.example>")
    assert (answer.metadata.get("event_type"), answer.metadata.get("reply_via")) == ("reply_received", "mailbox")
    assert "event_type" not in forward.metadata
    states = dict((await db_session.execute(text("SELECT id, status FROM enrollments WHERE id IN (:a, :b)"), {"a": enrollment, "b": other})).all())
    assert (states[enrollment], states[other]) == ("stopped", "active")
    assert await db_session.scalar(text("SELECT sequence_status FROM contacts WHERE id = :id"), {"id": prospect}) == "replied"


def test_list_bulk_and_auto_reply_headers_mark_mail_as_machine_sent():
    assert bulk_reason({"list-unsubscribe": "<mailto:x@y>"}) == "mailing list"
    assert bulk_reason({"precedence": "Bulk"}) == "precedence: bulk"
    assert bulk_reason({"auto-submitted": "auto-replied"}) == "auto-submitted: auto-replied"
    assert bulk_reason({"auto-submitted": "no", "subject": "Hi"}) == ""


def test_the_parser_keeps_the_thread_labels_and_headers():
    raw = {"threadId": "t1", "internalDate": "1761472800000", "labelIds": ["INBOX", "CATEGORY_UPDATES"], "payload": {"mimeType": "text/plain", "body": {}, "headers": [
        {"name": "Message-ID", "value": "<m3@acme.example>"}, {"name": "From", "value": "Pat <pat@acme.example>"}, {"name": "To", "value": "rep@beacon.li"},
        {"name": "In-Reply-To", "value": "<m2@beacon.li>"}, {"name": "References", "value": "<m1@acme.example> <m2@beacon.li>"},
        {"name": "List-Id", "value": "<news.acme.example>"},
    ]}}  # fmt: skip
    msg = GmailInboxClient(inbox="rep@beacon.li", token_payload={"token": "t"})._parse_message(raw, "g3")
    assert (msg.in_reply_to, msg.references, msg.labels, msg.bulk_reason) == ("<m2@beacon.li>", ["<m1@acme.example>", "<m2@beacon.li>"], ["INBOX", "CATEGORY_UPDATES"], "mailing list")


async def _connect(db_session, user_id, address, *, synced_ago=None, history_done=True, error=None, active=True, days_connected=30):
    epoch = int(time.time()) - synced_ago if synced_ago is not None else None
    await db_session.execute(text(
        "INSERT INTO user_email_connections (id, user_id, email_address, token_data, last_sync_epoch, backfill_completed, last_error, is_active, connected_at, updated_at) "
        "VALUES (:id, :u, :a, '{}'::jsonb, :e, :h, :err, :act, now() - make_interval(days => :d), now())"
    ), {"id": uuid.uuid4(), "u": user_id, "a": address, "e": epoch, "h": history_done, "err": error, "act": active, "d": days_connected})  # fmt: skip


async def test_the_team_view_shows_who_has_connected_and_whose_mailbox_needs_attention(api, db_session):
    head = await make_user(db_session, role="admin", name="John Head")
    ok, expired = [await make_user(db_session, role="sdr", name=n) for n in ("Ana Ok", "Ben Expired")]
    await make_user(db_session, role="sdr", name="Cy Missing")
    await _connect(db_session, ok, "ana@beacon.li", synced_ago=120)
    await _connect(db_session, ok, "ana@beaconli.com", synced_ago=60, history_done=False, days_connected=2)
    await _connect(db_session, expired, "ben@beacon.li", synced_ago=7200, error="invalid_grant: Token has been expired or revoked.", active=False)

    team = (await api.get("/api/v2/mailboxes/team", headers=bearer(token_for(head, "admin")))).json()
    people = {p["name"]: p for p in team["people"]}
    assert [people[n]["state"] for n in ("Ana Ok", "Ben Expired", "Cy Missing")] == ["ok", "attention", "none"]
    assert [(m["address"], m["state"], m["primary"]) for m in people["Ana Ok"]["mailboxes"]] == [("ana@beacon.li", "connected", True), ("ana@beaconli.com", "catching_up", False)]
    assert people["Ben Expired"]["mailboxes"][0]["state"] == "reconnect"
    assert team["people"][0]["state"] == "none" and team["missing"] >= 1 and team["attention"] >= 1
    assert (await api.get("/api/v2/mailboxes/team", headers=bearer(token_for(ok, "sdr")))).status_code == 403
    mine = (await api.get("/api/v2/mailboxes/me", headers=bearer(token_for(expired, "sdr")))).json()
    assert mine["state"] == "attention" and "token_data" not in str(mine)


async def test_anyone_keeps_their_own_never_log_list_and_the_sales_head_keeps_everyones(api, db_session):
    head, rep, other = await make_user(db_session, role="admin"), await make_user(db_session, role="sdr"), await make_user(db_session, role="sdr")
    as_head, as_rep, as_other = bearer(token_for(head, "admin")), bearer(token_for(rep, "sdr")), bearer(token_for(other, "sdr"))

    mine = await api.post("/api/v2/mailboxes/never-log", json={"value": " Friend@Family.example "}, headers=as_rep)
    assert mine.status_code == 201 and (mine.json()["value"], mine.json()["kind"], mine.json()["everyone"]) == ("friend@family.example", "address", False)
    assert (await api.post("/api/v2/mailboxes/never-log", json={"value": "legal.example", "everyone": True}, headers=as_rep)).status_code == 403
    firm = await api.post("/api/v2/mailboxes/never-log", json={"value": "@www.Legal.example", "everyone": True}, headers=as_head)
    assert firm.status_code == 201 and firm.json()["value"] == "legal.example" and firm.json()["kind"] == "domain"
    assert (await api.post("/api/v2/mailboxes/never-log", json={"value": "legal.example", "everyone": True}, headers=as_head)).status_code == 409
    assert (await api.post("/api/v2/mailboxes/never-log", json={"value": "beacon.li"}, headers=as_rep)).status_code == 422
    assert (await api.post("/api/v2/mailboxes/never-log", json={"value": "not an address"}, headers=as_rep)).status_code == 422

    lists = (await api.get("/api/v2/mailboxes/never-log", headers=as_rep)).json()
    assert [e["value"] for e in lists["mine"]] == ["friend@family.example"] and "legal.example" in [e["value"] for e in lists["everyone"]]
    assert lists["can_edit_everyone"] is False
    assert (await api.get("/api/v2/mailboxes/never-log", headers=as_other)).json()["mine"] == []
    assert (await api.delete(f"/api/v2/mailboxes/never-log/{mine.json()['id']}", headers=as_other)).status_code == 404
    assert (await api.delete(f"/api/v2/mailboxes/never-log/{firm.json()['id']}", headers=as_rep)).status_code == 403
    assert (await api.delete(f"/api/v2/mailboxes/never-log/{firm.json()['id']}", headers=as_head)).status_code == 204
    assert (await api.delete(f"/api/v2/mailboxes/never-log/{mine.json()['id']}", headers=as_rep)).status_code == 204
