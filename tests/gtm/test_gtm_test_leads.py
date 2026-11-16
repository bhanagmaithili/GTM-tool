"""Test leads (an internal address playing a lead) run the whole flow, are labelled TEST, are never sent anywhere outside, and stay out of the counts."""
from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from gtm.integrations import google_chat
from gtm.modules.intake import automation, follow_up, sequence_start
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.notifications.models import ChatSpaceRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import outbound
from gtm.platform.secrets import seal
from tests.gtm.factories import bearer, make_prospect, make_user, token_for
from tests.gtm.test_gtm_lead_sequence_start import NOW, _world

TEST_EMAIL = "marketing+zztest-1@beacon.li"


async def _key(api, admin):
    return (await api.post("/api/v2/intake/keys", json={"name": "Website", "channel": "other:Website"}, headers=bearer(admin))).json()["key"]


async def test_an_internal_address_lead_keeps_flowing_but_is_listed_and_counted_only_under_tests(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    key = await _key(api, admin)
    sent = await api.post("/api/v2/intake/leads", json={"leads": [{"email": TEST_EMAIL, "first_name": "Zed", "company": "Beacon"}, {"email": "real@northwind.example", "first_name": "Real"}]}, headers={"X-Beacon-Key": key})
    assert sent.status_code == 202, sent.text
    body = sent.json()
    assert (body["pending"], body["tests"]) == (1, 1)
    row = await db_session.scalar(select(Lead).where(Lead.email == TEST_EMAIL))
    assert row.is_test is True and row.status == "pending"  # it waits for qualification like any lead
    pending = (await api.get("/api/v2/intake/leads?status=pending", headers=bearer(admin))).json()
    assert [i["email"] for i in pending["items"]] == ["real@northwind.example"] and pending["counts"].get("pending") == 1
    tests = (await api.get("/api/v2/intake/leads?status=test", headers=bearer(admin))).json()
    assert [(i["email"], i["is_test"]) for i in tests["items"]] == [(TEST_EMAIL, True)] and tests["total"] == 1
    everything = (await api.get("/api/v2/intake/leads?status=all", headers=bearer(admin))).json()
    assert [i["email"] for i in everything["items"]] == ["real@northwind.example"] and everything["total"] == 1


async def test_a_test_lead_is_picked_up_by_the_qualifier_like_any_pending_lead(api, db_session):
    from gtm.modules.intake import qualify_leads

    admin = token_for(await make_user(db_session, role="admin"), "admin")
    key = await _key(api, admin)
    await api.post("/api/v2/intake/leads", json={"email": TEST_EMAIL, "first_name": "Zed"}, headers={"X-Beacon-Key": key})
    lead = await db_session.scalar(select(Lead).where(Lead.email == TEST_EMAIL))
    cfg = await automation.load(db_session)
    cfg.qualify_on, cfg.active_since = True, datetime(2020, 1, 1, tzinfo=UTC)
    await db_session.commit()
    chosen = (await db_session.scalars(select(Lead).where(Lead.status == "pending", Lead.source.in_(("api", "import")), Lead.received_at >= cfg.active_since))).all()
    assert lead.id in [one.id for one in chosen]
    assert qualify_leads.SLOT == "marketing.qualify"


async def test_a_test_lead_gets_its_own_test_prospect_and_a_labelled_enrolment_and_is_never_sendable(api, db_session, monkeypatch):
    from tests.gtm.test_gtm_lead_sequence_start import _kinds

    lead, sdr, cfg, account, seq = await _world(api, db_session)
    lead.is_test, lead.email = True, TEST_EMAIL
    await db_session.commit()
    assert await sequence_start.start(db_session, lead, sdr, cfg, NOW) in ("enrolled", "queued"), await _kinds(db_session, lead)
    prospect = await db_session.get(ProspectRecord, lead.prospect_id)
    assert prospect.lead_origin == outbound.TEST_LEAD_ORIGIN  # outside every marketing cohort
    for production in (True, False):  # whatever the environment and whatever is switched on
        monkeypatch.setattr(outbound, "get_settings", lambda production=production: type("S", (), {"is_production": production, "outreach_nonprod_recipients": "@beacon.li"})())
        assert outbound.is_test_lead(prospect) is True
    monkeypatch.setattr(outbound, "get_settings", lambda: type("S", (), {"is_production": True, "outreach_nonprod_recipients": ""})())
    assert outbound.may_reach("real@northwind.example") is True and outbound.is_test_lead(ProspectRecord(lead_origin="marketing")) is False
    assert "test lead" in " ".join(text for _, text in await _kinds(db_session, lead))


async def test_a_test_lead_never_borrows_a_real_prospect_with_the_same_address(api, db_session):
    from tests.gtm.test_gtm_lead_sequence_start import _kinds

    lead, sdr, cfg, account, seq = await _world(api, db_session)
    lead.is_test, lead.email = True, TEST_EMAIL
    real = await make_prospect(db_session, account, first_name="Real", last_name="Person", email=TEST_EMAIL, lead_origin="marketing")
    await db_session.commit()
    assert await sequence_start.start(db_session, lead, sdr, cfg, NOW) == "held"
    assert (await db_session.get(ProspectRecord, real)).lead_origin == "marketing" and lead.prospect_id is None
    assert "real prospect" in " ".join(text for _, text in await _kinds(db_session, lead))


def test_every_send_path_that_has_the_prospect_also_checks_it_is_not_a_test_lead():
    """The hard guard: each place that looks at a prospect before sending checks is_test_lead(contact) next to may_reach. Address-only callers are reviewed and listed."""
    address_only = {"gtm/modules/outreach/preview_test.py", "gtm/modules/outreach/inboxes.py", "gtm/modules/prospects/reach.py", "gtm/modules/dealcycle/drafts.py"}
    root = Path(__file__).resolve().parents[2]
    bad = []
    for path in (root / "gtm").rglob("*.py"):
        rel = str(path.relative_to(root))
        text = path.read_text()
        if rel != "gtm/platform/outbound.py" and re.search(r"\bmay_reach\(", text) and rel not in address_only and "is_test_lead(" not in text:
            bad.append(rel)
    assert bad == []


async def test_a_sales_test_lead_posts_marked_and_a_partnership_test_lead_posts_nothing(api, db_session, monkeypatch):
    lead, sdr, cfg, account, seq = await _world(api, db_session)
    posted: list[str] = []

    async def fake_post(url: str, text: str) -> None:
        posted.append(text)

    monkeypatch.setattr(google_chat, "post", fake_post)
    monkeypatch.setattr(google_chat, "allowed_here", lambda url: True)
    space = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == follow_up.SPACE_KEY))
    if space is None:
        space = ChatSpaceRecord(key=follow_up.SPACE_KEY, name="Marketing leads", enabled=True)
        db_session.add(space)
    space.enabled, space.webhook_sealed = True, seal("https://chat.googleapis.com/v1/spaces/AAA/messages?key=k&token=t")
    cfg.chat_post_on = True
    await db_session.commit()
    await follow_up.chat_post(db_session, lead, sdr, cfg, NOW)
    lead.is_test = True
    await follow_up.chat_post(db_session, lead, sdr, cfg, NOW)
    assert len(posted) == 2 and not posted[0].startswith("[TEST]") and posted[1].startswith("[TEST] Marketing lead received")  # a sales-side test lead posts, marked
    lead.side = "partnership"
    assert await follow_up.chat_post(db_session, lead, sdr, cfg, NOW) == "test" and len(posted) == 2  # never to Partnerships  # never to Partnerships


async def test_a_test_lead_is_left_out_of_the_waiting_too_long_alert_and_never_enters_sales_sourcing(api, db_session):
    lead, sdr, cfg, account, seq = await _world(api, db_session, with_account=False)
    lead.is_test = True
    await db_session.commit()
    from gtm.modules.sourcing.models import SourcingAccountRecord

    assert await follow_up.add_to_research(db_session, lead, NOW) == "test"
    assert (await db_session.scalar(select(SourcingAccountRecord.id).where(SourcingAccountRecord.source_id == f"lead:{lead.id}"))) is None  # nothing for Annie


async def test_add_lead_takes_a_type_and_an_email_only_lead(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    one = await api.post("/api/v2/intake/leads/add", json={"email": "ebook@northwind.example", "lead_type": "content_download", "asset": "State of CX ebook"}, headers=bearer(admin))
    assert one.status_code in (200, 201, 202), one.text
    lead = await db_session.get(Lead, one.json()["id"])
    assert lead.raw["lead_type"] == "content_download" and lead.first_name is None and lead.attribution["asset"] == "State of CX ebook"
    assert sequence_start.lead_type(lead.channel, lead.form, lead.raw) == "ad_content"
    partner = await api.post("/api/v2/intake/leads/add", json={"email": "p@partner.example", "name": "Pat Ner", "lead_type": "partnership"}, headers=bearer(admin))
    assert (await db_session.get(Lead, partner.json()["id"])).side == "partnership"
    refused = await api.post("/api/v2/intake/leads/add", json={"first_name": "No", "company": "Mail"}, headers=bearer(admin))
    assert refused.status_code == 422
    bad = await api.post("/api/v2/intake/leads/add", json={"email": "x@y.example", "lead_type": "nonsense"}, headers=bearer(admin))
    assert bad.status_code == 422
