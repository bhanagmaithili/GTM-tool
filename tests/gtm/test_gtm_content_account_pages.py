"""Lane 2 row 28, Account pages: a page about one account goes to Framer as a DRAFT in its own collection (against a fake Framer: real Framer is never called), and the per-account record shows where it stands. Marketing only."""
from __future__ import annotations

import uuid

from sqlalchemy import text

from gtm.modules.content.tool_publish_framer_channels import ACCOUNT_PAGES
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for
from tests.gtm.test_gtm_tool_publish_framer import FAKE, _framer, _marketer, _row  # noqa: F401  (the fake Framer and its autouse fixture)

PIECES = "/api/v2/content-pieces"
PERMS = "/api/v2/client-permissions"
FIELDS = ["Title", "Slug", "Body", "Meta title", "Meta description", "FAQ", "CRM ID", "Author", "Published date", "Account", "Hero image"]


async def _on(api, db_session):
    _, head = await _marketer(db_session, "admin")
    answer = await api.put(f"{PIECES}/publish-slots/{ACCOUNT_PAGES.slot}", headers=head, json={"enabled": True, "settings": {"collection": "Account pages", "live_page_base": "https://www.beacon.li/accounts/"}})
    assert answer.status_code == 200, answer.text


async def _customer(db_session, api, name="Acme Corp"):
    _, mine = await _marketer(db_session)
    """A customer (a Closed Won deal) whose sign-off for using their name is on record: a page that names a customer cannot be approved without it."""
    account = await make_account(db_session, name=name)
    await make_deal(db_session, account, stage="closed_won")
    perm = (await api.post(PERMS, headers=mine, json={"account_id": str(account), "kind": "logo"})).json()
    await api.patch(f"{PERMS}/{perm['id']}", headers=mine, json={"status": "granted", "granted_by_name": "Jo Park", "evidence_url": "https://drive.example/signoff.pdf"})
    return account


async def _approved(api, db_session, account_id, body="## Why Acme chose Beacon\n\nAcme went live in a month.\n"):
    _, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    payload = {"title": "Acme and Beacon", "kind": "account_page", "channel": "Account pages", "body": body, "approver_id": str(approver)}
    if account_id:
        payload["account_id"] = str(account_id)
    made = await api.post(PIECES, headers=mine, json=payload)
    assert made.status_code in (200, 201), made.text
    pid = made.json()["id"]
    await db_session.execute(text("UPDATE content_pieces SET publish_meta_title = 'Acme | Beacon', publish_meta_description = 'Acme on Beacon.', publish_slug = 'acme' WHERE id = :id"), {"id": pid})
    await db_session.commit()
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    answered = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert answered.status_code == 200, answered.text
    return pid, mine


async def test_an_account_page_becomes_a_draft_item_with_the_accounts_name_and_the_record_shows_it(api, db_session):
    FAKE.collection_list = [{"id": "col-acc", "name": "Account pages", "fields": FIELDS}]
    await _on(api, db_session)
    account = await _customer(db_session, api)
    pid, mine = await _approved(api, db_session, account)
    row = await _row(db_session, pid)
    assert row.state == "staged" and row.slot == ACCOUNT_PAGES.slot and row.external_id
    sent = FAKE.upserts[0]
    assert sent["collection"] == "col-acc" and sent["crm_id"] == pid
    assert (sent["fields"]["Account"], sent["fields"]["Slug"], sent["fields"]["Title"]) == ("Acme Corp", "acme", "Acme and Beacon")
    assert "Hero image" not in sent["fields"]  # a field the CRM does not fill in is never written
    assert len(FAKE.upserts) == 1 and not hasattr(FAKE, "published")  # one draft, no publish call exists
    rows = (await api.get(f"{PIECES}/account-pages", headers=mine)).json()
    assert [(r["piece_id"], r["account_name"], r["framer_state"], r["framer_item_id"], r["has_text"]) for r in rows] == [(pid, "Acme Corp", "staged", row.external_id, True)]
    assert (await api.get(f"{PIECES}/account-pages", headers=mine, params={"account_id": str(uuid.uuid4())})).json() == []


async def test_an_account_page_with_no_account_says_so_and_nothing_goes_to_framer(api, db_session):
    FAKE.collection_list = [{"id": "col-acc", "name": "Account pages", "fields": FIELDS}]
    await _on(api, db_session)
    pid, _ = await _approved(api, db_session, None)
    row = await _row(db_session, pid)
    assert row.state == "failed" and "account it is about" in row.note and FAKE.upserts == []


async def test_a_collection_without_the_account_field_is_said_in_plain_words(api, db_session):
    FAKE.collection_list = [{"id": "col-acc", "name": "Account pages", "fields": [f for f in FIELDS if f != "Account"]}]
    await _on(api, db_session)
    pid, _ = await _approved(api, db_session, await _customer(db_session, api))
    row = await _row(db_session, pid)
    assert row.state == "failed" and "Account" in row.note and FAKE.upserts == []


async def test_the_slot_starts_off_and_an_account_page_is_not_sent_while_it_is(api, db_session):
    FAKE.collection_list = [{"id": "col-acc", "name": "Account pages", "fields": FIELDS}]
    pid, mine = await _approved(api, db_session, await _customer(db_session, api))
    assert await _row(db_session, pid) is None and FAKE.upserts == []
    assert [r["framer_state"] for r in (await api.get(f"{PIECES}/account-pages", headers=mine)).json()] == [None]


async def test_ae_sdr_partnerships_and_viewer_cannot_read_the_record_in_any_workspace(api, db_session):
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in ({}, {workspace.HEADER: "marketing"}, {workspace.HEADER: "partner"}):
            assert (await api.get(f"{PIECES}/account-pages", headers={**bearer(token_for(user, role)), **headers})).status_code == 403, (role, headers)
