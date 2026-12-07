"""Website forms into the CRM (Framer webhook): off by default, signed, kept before anything else, never a lost lead."""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from gtm.modules.intake import automation, website
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord, WebsiteCaptureRecord
from tests.gtm.factories import bearer, make_user, token_for

SECRET = "whsec_test_secret_0123456789"
PATH = "/api/v2/intake/webhooks/framer/"


def _sign(body: bytes, submission: str | None, secret: str = SECRET, with_id: bool = True) -> str:
    return "sha256=" + hmac.new(secret.encode(), body + ((submission or "").encode() if with_id else b""), hashlib.sha256).hexdigest()


async def _setup(api, db_session, *, on=True):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    await api.put("/api/v2/intake/website/secret", json={"secret": SECRET}, headers=bearer(admin))
    await api.put("/api/v2/intake/website/forms", headers=bearer(admin), json={"forms": [
        {"form_key": "demo", "label": "Request a demo", "lead_type": "demo_request", "channel": "other:Website"},
        {"form_key": "ebook", "label": "Ebook download", "lead_type": "content_download"},
        {"form_key": "partners", "label": "Partner with us", "lead_type": "partnership"},
    ]})
    if on:
        await api.put("/api/v2/intake/automation", json={"website_webhook_on": True}, headers=bearer(admin))
    return admin


async def _send(api, key, payload, *, submission="sub-1", signed=True, secret=SECRET, headers=None):
    body = json.dumps(payload).encode()
    h = {"content-type": "application/json", "framer-webhook-submission-id": submission, **(headers or {})}
    if signed:
        h["framer-signature"] = _sign(body, submission, secret)
    return await api.post(PATH + key, content=body, headers=h)


async def _count(db_session, model):
    return await db_session.scalar(select(func.count()).select_from(model))


# ---- the pure parts --------------------------------------------------------------------------------------------------------------------------


def test_signature_accepts_only_body_plus_submission_id():
    body = b'{"a": 1}'
    good = hmac.new(SECRET.encode(), body + b"s1", hashlib.sha256).hexdigest()
    plain = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
    assert website.signature_ok([SECRET], body, "s1", "sha256=" + good) and website.signature_ok([SECRET], body, "s1", good)
    assert not website.signature_ok([SECRET], body, "s1", plain) and not website.signature_ok([SECRET], body, None, plain) and not website.signature_ok([SECRET], body, None, good)
    assert not website.signature_ok([SECRET], body, "s1", None) and not website.signature_ok([SECRET], body, "s1", "")
    assert not website.signature_ok([SECRET], body + b" ", "s1", good) and not website.signature_ok(["other"], body, "s1", good) and not website.signature_ok([], body, "s1", good)


def test_the_signature_is_compared_in_constant_time(monkeypatch):
    calls = []
    real = hmac.compare_digest
    monkeypatch.setattr(website.hmac, "compare_digest", lambda a, b: calls.append(1) or real(a, b))
    body = b"{}"
    good = hmac.new(SECRET.encode(), body + b"s", hashlib.sha256).hexdigest()
    assert website.signature_ok([SECRET, "second"], body, "s", good)
    assert len(calls) == 2  # every secret is compared, even after the first matched


def test_a_timestamp_outside_the_window_is_stale_and_none_is_fine():
    now = datetime(2026, 11, 16, 12, 0, tzinfo=UTC)
    assert website.fresh(None, now) and website.fresh(str(now.timestamp()), now) and website.fresh(str(int(now.timestamp() * 1000)), now)
    assert not website.fresh(str((now - timedelta(minutes=6)).timestamp()), now) and not website.fresh("soon", now)


def test_field_labels_are_mapped_by_alias_and_the_rest_rides_along():
    lead = website.to_lead({"Work Email": "a@acme.example", "First name": "Ada", "Last Name": "L", "Company Name": "Acme", "Job title": "Ops manager", "UTM Source": "li",
                            "How can we help?": "Demo please", "Event": "Summit", "hp": ""}, None, "demo", "s1")  # fmt: skip
    assert (lead.email, lead.first_name, lead.last_name, lead.company, lead.title, lead.utm_source, lead.message) == ("a@acme.example", "Ada", "L", "Acme", "Ops manager", "li", "Demo please")
    assert lead.model_extra["Event"] == "Summit" and lead.lead_type == "other" and lead.external_id == "s1"


def test_click_id_fields_in_hidden_form_fields_are_mapped_and_keep_their_case():
    lead = website.to_lead({"Work Email": "a@acme.example", "gclid": "Cj0KCQ-AbC", "li_fat_id": "9f3a", "rdt_cid": "RdT9", "fbclid": "IwAR0x", "_fbc": "fb.1.123.IwAR0x", "gbraid": "", "Page": "https://beacon.li/demo"}, None, "demo", "s2")
    assert (lead.gclid, lead.li_fat_id, lead.rdt_cid, lead.fbclid, lead.fbc, lead.gbraid) == ("Cj0KCQ-AbC", "9f3a", "RdT9", "IwAR0x", "fb.1.123.IwAR0x", None)


def test_the_rate_limit_answers_after_thirty_a_minute_from_one_address():
    website._rate.clear()
    assert [website.over_rate("1.1.1.1", "demo", now=1.0) for _ in range(31)].count(True) == 1
    assert not website.over_rate("2.2.2.2", "demo", now=1.0) and not website.over_rate("1.1.1.1", "demo", now=100.0)


# ---- the route -------------------------------------------------------------------------------------------------------------------------------


async def test_off_by_default_it_answers_404_and_stores_nothing(api, db_session):
    await _setup(api, db_session, on=False)
    r = await _send(api, "demo", {"email": "a@acme.example"})
    assert r.status_code == 404 and await _count(db_session, WebsiteCaptureRecord) == 0 and await _count(db_session, Lead) == 0


async def test_a_bad_or_missing_signature_is_401_and_nothing_is_stored(api, db_session):
    await _setup(api, db_session)
    for kwargs in ({"signed": False}, {"secret": "wrong-secret-0123456789"}):
        r = await _send(api, "demo", {"email": "a@acme.example"}, **kwargs)
        assert r.status_code == 401
    stale = await _send(api, "demo", {"email": "a@acme.example"}, headers={"framer-webhook-timestamp": "1000"})
    assert stale.status_code == 401
    assert await _count(db_session, WebsiteCaptureRecord) == 0 and await _count(db_session, Lead) == 0


async def test_a_signed_demo_request_becomes_a_pending_lead_with_its_type_and_attribution(api, db_session):
    website._rate.clear()
    admin = await _setup(api, db_session)
    r = await _send(api, "demo", {"Email": "ada@livetree.example", "Name": "Ada Lovelace", "Company": "Livetree", "Message": "We want a demo", "utm_source": "LinkedIn", "Page": "https://beacon.li/demo?utm_medium=Paid"})
    assert r.status_code == 202 and r.json() == {"outcome": "lead"}
    lead = (await db_session.scalars(select(Lead))).one()
    assert lead.status == "pending" and lead.email == "ada@livetree.example" and lead.form == "Request a demo" and lead.channel and lead.raw["lead_type"] == "demo_request"
    assert lead.attribution["utm_source"] == "linkedin" and lead.attribution["utm_medium"] == "paid"
    cap = (await db_session.scalars(select(WebsiteCaptureRecord))).one()
    assert cap.outcome == "lead" and cap.lead_id == lead.id and "Livetree" in cap.body
    assert "whsec" not in json.dumps((await api.get("/api/v2/intake/website", headers=bearer(admin))).json())  # the secret is never returned


async def test_a_retry_of_the_same_submission_is_one_lead(api, db_session):
    website._rate.clear()
    await _setup(api, db_session)
    for _ in range(3):
        assert (await _send(api, "demo", {"email": "ada@livetree.example"}, submission="same")).status_code == 202
    assert await _count(db_session, Lead) == 1
    outcomes = sorted((await db_session.scalars(select(WebsiteCaptureRecord.outcome))).all())
    assert outcomes == ["duplicate", "duplicate", "lead"]


async def test_an_email_only_content_form_is_a_low_intent_lead_not_a_rejection(api, db_session):
    website._rate.clear()
    await _setup(api, db_session)
    assert (await _send(api, "ebook", {"email": "reader@gmail.com"}, submission="e1")).json() == {"outcome": "lead"}
    lead = (await db_session.scalars(select(Lead))).one()
    assert lead.status == "pending" and lead.domain is None and lead.raw["lead_type"] == "content_download"


async def test_a_name_only_submission_is_kept_for_a_person_never_dropped(api, db_session):
    website._rate.clear()
    await _setup(api, db_session)
    assert (await _send(api, "ebook", {"name": "Grace Hopper"}, submission="n1")).json() == {"outcome": "lead"}
    lead = (await db_session.scalars(select(Lead))).one()
    assert lead.status == "pending" and lead.first_name == "Grace" and lead.reason and lead.email is None


async def test_an_unknown_form_key_is_still_a_lead_of_type_other_with_a_note(api, db_session):
    website._rate.clear()
    await _setup(api, db_session)
    assert (await _send(api, "brand-new-form", {"email": "x@acme.example"}, submission="u1")).json() == {"outcome": "lead"}
    lead = (await db_session.scalars(select(Lead))).one()
    assert lead.raw["lead_type"] == "other" and lead.form == "brand-new-form"
    notes = (await db_session.scalars(select(LeadActivityRecord.summary).where(LeadActivityRecord.lead_id == lead.id))).all()
    assert any("isn't in the website forms table" in n for n in notes)


async def test_a_partnership_form_marks_the_lead_partnership(api, db_session):
    website._rate.clear()
    await _setup(api, db_session)
    await _send(api, "partners", {"email": "p@agency.example", "company": "Agency"}, submission="p1")
    assert (await db_session.scalars(select(Lead.side))).one() == "partnership"


async def test_a_filled_honeypot_is_kept_aside_not_deleted(api, db_session):
    website._rate.clear()
    await _setup(api, db_session)
    assert (await _send(api, "demo", {"email": "bot@acme.example", "hp": "gotcha"}, submission="h1")).json() == {"outcome": "spam"}
    lead = (await db_session.scalars(select(Lead))).one()
    assert lead.status == "test" and "hidden field" in lead.reason


async def test_bad_json_with_a_good_signature_is_kept_and_answered_202(api, db_session):
    website._rate.clear()
    await _setup(api, db_session)
    body = b"not json at all"
    r = await api.post(PATH + "demo", content=body, headers={"framer-signature": _sign(body, "b1"), "framer-webhook-submission-id": "b1"})
    assert r.status_code == 202 and r.json() == {"outcome": "error"}
    cap = (await db_session.scalars(select(WebsiteCaptureRecord))).one()
    assert cap.body == "not json at all" and cap.outcome == "error" and cap.lead_id is None


async def test_a_mapping_failure_leaves_the_capture_and_still_answers_202(api, db_session, monkeypatch):
    website._rate.clear()
    await _setup(api, db_session)

    async def boom(*args, **kwargs):
        raise RuntimeError("the lead table is on fire")

    monkeypatch.setattr(website.service, "receive", boom)
    r = await _send(api, "demo", {"email": "ada@livetree.example"}, submission="f1")
    assert r.status_code == 202 and r.json() == {"outcome": "error"}
    cap = (await db_session.scalars(select(WebsiteCaptureRecord))).one()
    assert cap.outcome == "error" and "on fire" in cap.error and "ada@livetree.example" in cap.body and await _count(db_session, Lead) == 0
    view = (await api.get("/api/v2/intake/website", headers=bearer(token_for(await make_user(db_session, role="admin", email="b@x.example"), "admin")))).json()
    assert view["captures_unmade"] == 1


async def test_a_failed_commit_after_the_capture_keeps_the_capture(api, db_session, monkeypatch):
    website._rate.clear()
    await _setup(api, db_session)
    real = website.process

    async def process_then_break(session, row, cfg, now):
        await real(session, row, cfg, now)
        raise RuntimeError("commit failed")

    monkeypatch.setattr(website, "process", process_then_break)
    r = await _send(api, "demo", {"email": "ada@livetree.example"}, submission="c1")
    assert r.status_code == 202 and r.json() == {"outcome": "error"}
    cap = (await db_session.scalars(select(WebsiteCaptureRecord))).one()
    assert cap.outcome == "error" and "ada@livetree.example" in cap.body


async def test_oversize_bodies_are_413_and_too_many_deliveries_are_429(api, db_session):
    website._rate.clear()
    await _setup(api, db_session)
    big = b'{"message": "' + b"x" * (website.MAX_BODY + 1) + b'"}'
    assert (await api.post(PATH + "demo", content=big, headers={"framer-signature": _sign(big, "z")})).status_code == 413
    codes = [(await _send(api, "ebook", {"email": f"r{i}@gmail.com"}, submission=f"r{i}")).status_code for i in range(32)]
    assert codes.count(429) == 2 and codes[0] == 202


async def test_the_old_secret_works_for_a_day_after_it_is_replaced(api, db_session):
    website._rate.clear()
    admin = await _setup(api, db_session)
    await api.put("/api/v2/intake/website/secret", json={"secret": "second-secret-0123456789"}, headers=bearer(admin))
    assert (await _send(api, "ebook", {"email": "a@gmail.com"}, submission="o1")).status_code == 202  # the first secret, still valid
    assert (await _send(api, "ebook", {"email": "b@gmail.com"}, submission="o2", secret="second-secret-0123456789")).status_code == 202
    assert (await _send(api, "ebook", {"email": "c@gmail.com"}, submission="o3", secret="neither-secret-0123456789")).status_code == 401


async def test_only_admins_change_the_secret_and_the_forms(api, db_session):
    rep = token_for(await make_user(db_session, role="sdr"), "sdr")
    assert (await api.put("/api/v2/intake/website/secret", json={"secret": SECRET}, headers=bearer(rep))).status_code == 403
    assert (await api.put("/api/v2/intake/website/forms", json={"forms": []}, headers=bearer(rep))).status_code == 403


async def test_a_form_left_out_of_the_table_is_switched_off_not_deleted(api, db_session):
    admin = await _setup(api, db_session)
    view = (await api.put("/api/v2/intake/website/forms", headers=bearer(admin), json={"forms": [{"form_key": "demo", "label": "Demo", "lead_type": "demo_request"}]})).json()
    assert {f["form_key"]: f["active"] for f in view["forms"]} == {"demo": True, "ebook": False, "partners": False, "web-roi-form": False}


# ---- the alert ----------------------------------------------------------------------------------------------------------------


async def test_the_new_switches_ship_off(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    view = (await api.get("/api/v2/intake/automation", headers=bearer(admin))).json()
    assert (view["website_webhook_on"], view["arrival_alert_on"]) == (False, False)


async def test_the_arrival_alert_is_off_without_its_switch(db_session):
    cfg = await automation.load(db_session)
    lead = Lead(source="api", status="pending", email="a@acme.example", form="Demo", raw={})
    db_session.add(lead)
    await db_session.flush()
    assert await website.arrival_alert(db_session, lead, cfg, datetime.now(UTC)) == "off"


async def test_the_arrival_alert_says_the_lead_is_waiting_for_qualification(db_session, monkeypatch):
    from gtm.modules.intake import side

    cfg = await automation.load(db_session)
    cfg.arrival_alert_on = True
    lead = Lead(source="api", status="pending", email="a@acme.example", first_name="Ada", company_name="Acme", form="Request a demo", raw={})
    db_session.add(lead)
    await db_session.flush()
    posted = []

    async def fake_post(session, space, lead, text, *args, **kwargs):  # the real one now also takes rule= and side=
        posted.append((space, text))
        return "posted"

    monkeypatch.setattr(side, "_post", fake_post)
    assert await website.arrival_alert(db_session, lead, cfg, datetime.now(UTC)) == "posted"
    assert posted[0][0] == "marketing_leads" and "waiting for qualification" in posted[0][1] and "Ada" in posted[0][1] and "Acme" in posted[0][1]


async def test_a_website_form_lead_reads_as_a_website_form_not_an_imported_list(api, db_session):
    website._rate.clear()
    admin = await _setup(api, db_session)
    await _send(api, "demo", {"email": "ada@livetree.example", "name": "Ada Lovelace", "company": "Livetree"}, submission="w1")
    lead = (await db_session.scalars(select(Lead))).one()
    assert lead.source == "import"  # stored as before, so the qualifier and everything else that reads it is unchanged
    shown = (await api.get("/api/v2/intake/leads?status=all", headers=bearer(admin))).json()["items"][0]
    assert shown["source"] == "website" and shown["form"] == "Request a demo"
    history = (await db_session.scalars(select(LeadActivityRecord.summary).where(LeadActivityRecord.lead_id == lead.id, LeadActivityRecord.kind == "arrived"))).first()
    assert "the form Request a demo" in history and "the list" not in history
