"""Action item model (Ask 1): type, source, status, Content also opens its Review and send piece, Mark as posted closes it and writes the link."""
from __future__ import annotations

import pytest
import uuid
from datetime import date

from sqlalchemy import select, text

from gtm.modules.content.models import ContentPieceRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan

pytestmark = pytest.mark.usefixtures("unseeded_chains")


async def test_a_content_item_opens_its_piece_and_mark_as_posted_closes_both(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    await _plan(db_session, harika)
    url = f"{BASE}/motions/be-found/items"
    made = (await api.post(url, json={"title": "Blog: onboarding", "channel": "Blog articles", "owner_id": str(harika), "item_type": "content", "source": "audit_finding", "source_ref": "site-audit#4"}, headers=ceo)).json()["item"]
    assert made["item_type"] == "content" and made["source"] == "audit_finding" and made["source_ref"] == "site-audit#4" and made["status"] == "todo"
    piece = (await db_session.scalars(select(ContentPieceRecord).where(ContentPieceRecord.title == "Blog: onboarding"))).one()
    assert piece.owner_id == harika and piece.channel == "Blog articles" and piece.status == "draft"
    for status, label in (("in_review", "In review"), ("blocked", "Blocked"), ("ready_to_post", "Ready to post")):
        moved = (await api.patch(f"{url}/{made['id']}", json={"status": status}, headers=ceo)).json()["item"]
        assert moved["status"] == status and moved["status_label"] == label
    assert (await api.patch(f"{url}/{made['id']}", json={"status": "nonsense"}, headers=ceo)).status_code == 422
    posted_url = f"{url}/{made['id']}/posted"
    assert (await api.post(posted_url, json={"url": "not a link"}, headers=ceo)).status_code == 422
    gate = await api.post(posted_url, json={"url": "https://example.com/blog/onboarding"}, headers=ceo)
    assert gate.status_code == 422 and "Approve it in Review and send first" in gate.text  # the customer sign-off gate cannot be bypassed
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE id = :i"), {"i": made["id"]})).scalar() == "open"
    await db_session.execute(text("UPDATE content_pieces SET status = 'approved' WHERE id = :i"), {"i": piece.id})
    await db_session.commit()
    await db_session.refresh(piece)
    done = (await api.post(posted_url, json={"url": "https://example.com/blog/onboarding"}, headers=ceo)).json()["item"]
    assert done["status"] == "done" and done["published_link"] == "https://example.com/blog/onboarding" and done["done_at"]
    await db_session.refresh(piece)
    assert piece.status == "approved"
    assert piece.posted_url == "https://example.com/blog/onboarding" and piece.posted_at is not None
    trail = (await api.get(f"{BASE}/trail", params={"record_id": made["id"]}, headers=ceo)).json()
    assert {t["action"] for t in trail} >= {"posted", "edit"}
    log = (await api.get(f"{BASE}/motions/be-found/log", headers=ceo)).json()
    assert any("Marked" in e["text"] and "posted" in e["text"] for e in log)


async def test_other_types_file_no_piece_and_a_conversion_fix_keeps_its_tag(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    url = f"{BASE}/motions/be-found/items"
    for kind in ("task", "campaign", "event_checklist", "conversion_fix"):
        row = (await api.post(url, json={"title": f"A {kind}", "item_type": kind}, headers=ceo)).json()["item"]
        assert row["item_type"] == kind and row["source"] == "person" and row["conversion"] is (kind == "conversion_fix")
    assert (await api.post(url, json={"title": "x", "item_type": "bogus"}, headers=ceo)).status_code == 422
    assert (await db_session.scalars(select(ContentPieceRecord))).first() is None


async def test_only_marketing_admins_can_mark_posted(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    row = (await api.post(f"{BASE}/motions/be-found/items", json={"title": "Post"}, headers=ceo)).json()["item"]
    for headers in (plain, (await _person(db_session, "admin"))[1], (await _person(db_session, "sales_head"))[1]):
        assert (await api.post(f"{BASE}/motions/be-found/items/{row['id']}/posted", json={"url": "https://example.com/x"}, headers=headers)).status_code == 403
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE id = :i"), {"i": row["id"]})).scalar() == "open"


async def test_a_campaign_item_can_link_read_only_to_an_outreach_campaign_or_a_marketing_run(api, db_session):
    from gtm.modules.content_sequences.models import ContentSequenceRecord
    from gtm.modules.sequences.models import SequenceRecord

    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    seq, run = SequenceRecord(name="Tier 1 intro", owner_id=harika, created_at=utc_now_naive(), updated_at=utc_now_naive()), ContentSequenceRecord(name="Company post", interval_days=7, start_date=date(2026, 11, 16))
    db_session.add_all([seq, run, SequenceRecord(name="Partner intro", owner_id=harika, workspace="partner", created_at=utc_now_naive(), updated_at=utc_now_naive())])
    await db_session.commit()
    choices = (await api.get(f"{BASE}/campaigns", headers=ceo)).json()
    assert {(c["ref"], c["kind"], c["name"]) for c in choices} == {(f"sequence:{seq.id}", "sequence", "Tier 1 intro"), (f"content_sequence:{run.id}", "content_sequence", "Company post")}
    assert (await api.get(f"{BASE}/campaigns", headers=plain)).status_code == 403
    partner = SequenceRecord(name="Partner intro", owner_id=harika, workspace="partner", created_at=utc_now_naive(), updated_at=utc_now_naive())
    db_session.add(partner)
    await db_session.commit()
    assert (await api.post(f"{BASE}/motions/be-found/items", json={"title": "Sneaky", "item_type": "campaign", "campaign_ref": f"sequence:{partner.id}"}, headers=ceo)).status_code == 422
    url = f"{BASE}/motions/be-found/items"
    assert (await api.post(url, json={"title": "Launch", "item_type": "campaign", "campaign_ref": f"sequence:{uuid.uuid4()}"}, headers=ceo)).status_code == 422
    made = (await api.post(url, json={"title": "Launch", "item_type": "campaign", "campaign_ref": f"sequence:{seq.id}"}, headers=ceo)).json()["item"]
    page = (await api.get(f"{BASE}/motions/be-found", headers=ceo)).json()
    row = next(i for i in page["items"] if i["id"] == made["id"])
    assert row["campaign_ref"] == f"sequence:{seq.id}" and row["campaign_name"] == "Outreach campaign: Tier 1 intro"
    moved = (await api.patch(f"{url}/{made['id']}", json={"campaign_ref": f"content_sequence:{run.id}"}, headers=ceo)).json()["item"]
    assert moved["campaign_ref"] == f"content_sequence:{run.id}"
    assert (await api.patch(f"{url}/{made['id']}", json={"campaign_ref": None}, headers=ceo)).json()["item"]["campaign_ref"] is None
    await db_session.refresh(seq)
    assert seq.name == "Tier 1 intro"  # never written to
    other = (await api.post(url, json={"title": "Task", "campaign_ref": f"sequence:{seq.id}"}, headers=ceo)).json()["item"]
    assert other["campaign_ref"] is None  # only Campaign items carry the link


async def test_an_owner_or_approver_can_be_a_role_and_unresolved_ones_wait_on_the_admin_queue(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing", name="Harika")
    ae, _ = await _person(db_session, "ae", name="Priya")
    await _plan(db_session, harika)
    account = await make_account(db_session, name="Acme", assigned_to_id=ae)
    await db_session.commit()
    url = f"{BASE}/motions/be-found/items"
    assert (await api.post(url, json={"title": "x", "owner_role": "wizard"}, headers=ceo)).status_code == 422
    assert (await api.post(url, json={"title": "x", "approver_role": "account_owner", "account_id": str(uuid.uuid4())}, headers=ceo)).status_code == 422
    # Account owner resolves through the linked account.
    linked = (await api.post(url, json={"title": "Review ask", "approver_role": "account_owner", "account_id": str(account)}, headers=ceo)).json()["item"]
    assert linked["approver"]["name"] == "Priya" and linked["approver_role"] == "account_owner" and linked["approver_role_label"] == "Account owner" and linked["unassigned"] is False
    # No linked account: no person, so it is Unassigned and on the queue; its owner is not the admin who filed it.
    open_ = (await api.post(url, json={"title": "Review ask 2", "approver_role": "account_owner"}, headers=ceo)).json()["item"]
    assert open_["approver"] is None and open_["unassigned"] is True
    product = (await api.post(url, json={"title": "Product check", "owner_role": "product"}, headers=ceo)).json()["item"]
    assert product["owner"] is None and product["unassigned"] is True
    assert (await db_session.execute(text("SELECT assigned_to_id FROM tasks WHERE id = :i"), {"i": product["id"]})).scalar() is None
    queue = (await api.get(f"{BASE}/unassigned", headers=ceo)).json()
    assert {(q["title"], q["side"], q["role_label"]) for q in queue} == {("Review ask 2", "approver", "Account owner"), ("Product check", "owner", "Product")}
    # An admin picks a person: it leaves the queue.
    fixed = (await api.patch(f"{url}/{product['id']}", json={"owner_id": str(harika)}, headers=ceo)).json()["item"]
    assert fixed["owner"]["name"] == "Harika" and fixed["unassigned"] is False and fixed["owner_role"] == "product"
    assert {q["title"] for q in (await api.get(f"{BASE}/unassigned", headers=ceo)).json()} == {"Review ask 2"}
    # Channels carry roles too.
    page = (await api.get(f"{BASE}/motions/be-found", headers=ceo)).json()
    cid = page["channels"][0]["id"]
    changed = (await api.patch(f"{BASE}/channels/{cid}", json={"owner_user_id": None, "owner_role": "demo_team"}, headers=ceo)).json()
    assert changed["owner"] is None and changed["owner_role_label"] == "Demo team"
    assert ("Blog articles", "owner", "Demo team") in {(q["title"], q["side"], q["role_label"]) for q in (await api.get(f"{BASE}/unassigned", headers=ceo)).json()}
    assert (await api.get(f"{BASE}/unassigned", headers=plain)).status_code == 403


async def test_roles_resolve_through_the_shared_marketing_function_and_the_rest_stay_unassigned(api, db_session):
    from sqlalchemy.orm.attributes import flag_modified

    from gtm.modules.content import chains
    from gtm.modules.sourcing.settings import load

    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    product, _ = await _person(db_session, "marketing", name="Priya Product")
    client_step, _ = await _person(db_session, "marketing", name="Clara Client")
    await _plan(db_session, harika)
    settings = await load(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), chains.HOLDERS_KEY: {"product": str(product), "client": str(client_step)}}
    flag_modified(settings, "event_sweeps")
    await db_session.commit()
    url = f"{BASE}/motions/be-found/items"
    made = {role: (await api.post(url, json={"title": f"For {role}", "owner_role": role}, headers=ceo)).json()["item"] for role in ("product", "client_step", "named_answerer", "demo_team", "to_assign", "host_to_name", "marketing_agent")}
    assert made["product"]["owner"]["name"] == "Priya Product" and made["product"]["unassigned"] is False
    assert made["client_step"]["owner"]["name"] == "Clara Client"
    for role in ("named_answerer", "demo_team", "to_assign", "host_to_name", "marketing_agent"):
        assert made[role]["owner"] is None and made[role]["unassigned"] is True, role
