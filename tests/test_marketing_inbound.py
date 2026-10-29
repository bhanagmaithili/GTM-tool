"""Marketing Inbound: lead-origin gate wiring, deal source mapping, reason rules."""
from __future__ import annotations

import inspect

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import account_sourcing, contacts
from app.repositories.contact import ContactRepository
from app.services.contact_status_reason import resolve_contact_status_reason
from app.services.marketing_origin import channel_label, deal_marketing_source, normalize_channel


@pytest.mark.parametrize(
    "channel,events,expected",
    [
        ("Google Ads", None, "google_ads"),
        ("google_ads", None, "google_ads"),
        ("Events", ["CS Summit, London"], "events:CS Summit, London"),
        ("Webinar", None, "other:Webinar"),
        ("Round Table", ["RT Oct"], "events:RT Oct"),
        (None, None, "other:Marketing"),
        ("", None, "other:Marketing"),
    ],
)
def test_deal_marketing_source(channel, events, expected):
    assert deal_marketing_source(channel, events) == expected


def test_prospect_and_account_lists_take_an_origin_filter():
    # Every shared filter object must carry `origin`, or a list can't be scoped
    # to (or away from) marketing leads.
    assert "origin" in contacts.ContactFilters.__dataclass_fields__
    assert "origin" in account_sourcing.CompanySourcingFilters.__dataclass_fields__
    assert "origin" in inspect.signature(ContactRepository.list_with_company_name).parameters


def test_account_list_statement_leaves_marketing_accounts_out_by_default():
    src = inspect.getsource(account_sourcing.build_sourced_companies_stmt)
    # The gate is the shared helper (marketing-only accounts stay out unless an SDR worked them).
    assert "lead_origin" in src or "not_marketing_only_account" in src


def test_contact_status_reason_required_for_manual_change():
    with pytest.raises(HTTPException) as err:
        resolve_contact_status_reason({"account_status": "dnd"}, "cold")
    assert err.value.status_code == 422


def test_contact_status_reason_not_enforced_for_automation():
    # A call disposition rides along with the derived status: no manual-only payload.
    data = {"account_status": "reach_out_later", "call_disposition": "callback_requested"}
    assert resolve_contact_status_reason(data, "cold") is None


def test_contact_status_reason_saved_and_cleared():
    data = {"account_status": "dnd", "account_status_reason": "  Left the company "}
    assert resolve_contact_status_reason(data, "cold") == "Left the company"
    assert data["account_status_reason"] == "Left the company"
    back = {"account_status": "cold"}
    assert resolve_contact_status_reason(back, "dnd") is None
    assert back["account_status_reason"] is None


@pytest.mark.parametrize(
    "stored,expected",
    [
        ("google_ads", "Google Ads"),
        ("events:CS Summit, London", "Events — CS Summit, London"),
        ("events:", "Events"),
        ("other:Podcast", "Podcast"),
        ("", "Unspecified"),
        (None, "Unspecified"),
        ("Webinar", "Webinar"),
    ],
)
def test_channel_label(stored, expected):
    assert channel_label(stored) == expected


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Google Ads", "google_ads"),
        ("google_ads", "google_ads"),
        ("events:RT Oct", "events:RT Oct"),
        ("cs summit, london", "events:CS Summit, London"),
        ("Podcast", "other:Podcast"),
        ("", None),
    ],
)
def test_normalize_channel(text, expected):
    assert normalize_channel(text, ["CS Summit, London"]) == expected


def test_serialized_channel_passes_through_to_deal_source():
    assert deal_marketing_source("events:CS Summit, London") == "events:CS Summit, London"
    assert deal_marketing_source("other:Podcast") == "other:Podcast"


def test_marketing_added_email_single_prospect_with_account():
    from datetime import datetime

    from app.services.marketing_notify import build_marketing_added_email

    subject, plain, html_body = build_marketing_added_email(
        added_by="Maithili Bhanag",
        added_at=datetime(2026, 10, 22, 12, 30),
        source="Add Prospect form",
        accounts=[{"name": "Zinier", "website": "zinier.com", "channel": "events:CS Summit, London"}],
        prospects=[{"name": "Jane Smith", "title": "VP", "email": "jane@zinier.com", "account": "Zinier", "channel": "events:CS Summit, London"}],
    )
    assert subject == "Marketing Inbound: new account and prospect added — Zinier"
    for needle in ("Zinier", "zinier.com", "Jane Smith", "jane@zinier.com", "Events — CS Summit, London", "Maithili Bhanag", "Oct 22, 2026"):
        assert needle in plain
    assert "<table" in html_body


def test_marketing_added_email_upload_summary_caps_the_list():
    from datetime import datetime

    from app.services.marketing_notify import build_marketing_added_email

    accounts = [{"name": f"Acme {i}", "channel": "google_ads"} for i in range(60)]
    subject, plain, _ = build_marketing_added_email(
        added_by="Annie", added_at=datetime(2026, 10, 22), source="Upload: leads.xlsx", accounts=accounts, prospects=[]
    )
    assert subject == "Marketing Inbound: 60 accounts added"
    assert "…and 10 more" in plain


def test_marketing_added_email_recipients_are_annie_and_maithili():
    from app.services.account_assignment_notify import ALWAYS_NOTIFY_EMAILS

    assert set(ALWAYS_NOTIFY_EMAILS) == {"maithili@beacon.li", "annie@beacon.li"}


def test_assignment_reminder_recipients_and_email():
    from datetime import datetime

    from app.services.marketing_assignment_reminders import REMINDER_RECIPIENTS, build_reminder_email

    assert REMINDER_RECIPIENTS == ["maithili@beacon.li", "avinash@beacon.li", "john@beacon.li", "annie@beacon.li"]
    subject, plain, html_body = build_reminder_email(
        account="Zinier",
        role="sdr",
        rep_name="Jacob",
        assigned_at=datetime(2026, 10, 22, 7, 30),
        channel="events:CS Summit, London",
        prospects=[{"name": "Jane Smith", "title": "VP"}],
        prospect_total=7,
        url="https://crm.example/account-sourcing/abc",
    )
    assert subject == "Reminder: Zinier was assigned to Jacob (SDR) 24 hours ago — no activity yet"
    for needle in ("Zinier", "Jacob", "Events — CS Summit, London", "Jane Smith", "…and 6 more", "https://crm.example/account-sourcing/abc"):
        assert needle in plain
    assert "<a href=" in html_body


def test_assignment_tracking_only_records_marketing_accounts(monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services.marketing_assignment_tracking import assignment_changes

    class FakeCompany:  # shape the hook reads; a new account counts every set owner
        def __init__(self, origin, ae=None, sdr=None, shared_at=None, m_ae=None, m_sdr=None):
            self.lead_origin, self.assigned_to_id, self.sdr_id = origin, ae, sdr
            self.marketing_shared_at, self.marketing_ae_id, self.marketing_sdr_id = shared_at, m_ae, m_sdr

    import app.services.marketing_assignment_tracking as tracking

    # New account: no history lookup needed, so patch inspect out.
    monkeypatch.setattr(tracking, "inspect", lambda obj: SimpleNamespace(attrs=SimpleNamespace()))
    ae, sdr = uuid4(), uuid4()
    assert assignment_changes(FakeCompany("marketing", ae=ae, sdr=sdr), is_new=True) == [("ae", ae), ("sdr", sdr)]
    assert assignment_changes(FakeCompany(None, ae=ae, sdr=sdr), is_new=True) == []
    assert assignment_changes(FakeCompany("marketing"), is_new=True) == []
    # Shared account (regular, but with a marketing prospect): only the MARKETING pair counts.
    from datetime import datetime

    shared = FakeCompany(None, ae=ae, sdr=sdr, shared_at=datetime(2026, 10, 28), m_ae=None, m_sdr=sdr)
    assert assignment_changes(shared, is_new=True) == [("sdr", sdr)]


def test_channel_keys_and_labels_for_custom_channels():
    from app.services.marketing_origin import channel_label, label_map, make_channel_key, normalize_channel

    assert make_channel_key("Podcast Ads", {"google_ads"}) == "podcast_ads"
    assert make_channel_key("Podcast Ads", {"podcast_ads"}) == "podcast_ads_2"
    assert make_channel_key("Events", set()) == "events_channel"  # can't shadow a fixed channel
    labels = label_map([{"value": "podcast", "label": "Podcast"}, {"value": "google_ads", "label": "Google Ads (Paid)"}])
    assert channel_label("podcast", labels) == "Podcast"
    assert channel_label("google_ads", labels) == "Google Ads (Paid)"
    assert channel_label("some_removed_channel", labels) == "Some Removed Channel"  # hidden/unknown keys stay readable
    assert normalize_channel("podcast", labels=labels) == "podcast"
    assert normalize_channel("Google Ads (Paid)", labels=labels) == "google_ads"


def test_shared_account_marketing_owners_are_separate():
    from datetime import datetime
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services.marketing_share import is_shared_account, marketing_owner_ids, marketing_owner_names, mark_company_shared

    src_ae, src_sdr, m_ae, m_sdr = uuid4(), uuid4(), uuid4(), uuid4()
    marketing_only = SimpleNamespace(lead_origin="marketing", marketing_shared_at=None, assigned_to_id=src_ae, sdr_id=src_sdr,
                                     assigned_rep_name="Ae One", assigned_rep=None, sdr_name="Sdr One",
                                     marketing_ae_id=None, marketing_sdr_id=None, marketing_ae_name=None, marketing_sdr_name=None)
    shared = SimpleNamespace(lead_origin=None, marketing_shared_at=datetime(2026, 10, 28), assigned_to_id=src_ae, sdr_id=src_sdr,
                             assigned_rep_name="Sourcing Ae", assigned_rep=None, sdr_name="Sourcing Sdr",
                             marketing_ae_id=m_ae, marketing_sdr_id=m_sdr, marketing_ae_name="Mkt Ae", marketing_sdr_name="Mkt Sdr")
    # Marketing-only: the normal pair IS the marketing pair. Shared: the separate pair.
    assert marketing_owner_ids(marketing_only) == (src_ae, src_sdr)
    assert marketing_owner_ids(shared) == (m_ae, m_sdr)
    assert marketing_owner_names(shared) == ("Mkt Ae", "Mkt Sdr")
    assert is_shared_account(shared) and not is_shared_account(marketing_only)

    regular = SimpleNamespace(lead_origin=None, marketing_shared_at=None, marketing_added_at=None, marketing_channel=None)
    assert mark_company_shared(regular, "events:CS Summit") is True
    assert regular.marketing_shared_at is not None and regular.marketing_channel == "events:CS Summit"
    assert mark_company_shared(regular, "google_ads") is False  # already shared; channel kept
    assert regular.marketing_channel == "events:CS Summit"
    assert mark_company_shared(marketing_only, "x") is False  # marketing-only accounts aren't "shared"


def test_marketing_owners_can_edit_a_shared_account():
    from types import SimpleNamespace
    from uuid import uuid4

    from app.services.record_access import can_edit_record

    marketing_rep, stranger = uuid4(), uuid4()
    company = SimpleNamespace(assigned_to_id=uuid4(), sdr_id=uuid4(), marketing_ae_id=None, marketing_sdr_id=marketing_rep)
    assert can_edit_record(SimpleNamespace(id=marketing_rep, role="sdr", is_admin=False), company)
    assert not can_edit_record(SimpleNamespace(id=stranger, role="sdr", is_admin=False), company)


def test_channel_option_only_required_when_the_channel_has_options():
    from app.services.marketing_origin import is_complete_channel

    opts = [
        {"value": "reddit_ads", "label": "Reddit Ads", "items": []},          # no options yet
        {"value": "linkedin_ads", "label": "LinkedIn Ads", "items": ["Q4 Lead Gen"]},
        {"value": "events", "label": "Events"},
        {"value": "other", "label": "Other"},
    ]
    assert is_complete_channel("reddit_ads", opts) is True                    # nothing to choose -> channel alone is enough
    assert is_complete_channel("linkedin_ads", opts) is False                 # has options -> must pick one
    assert is_complete_channel("linkedin_ads:Q4 Lead Gen", opts) is True
    assert is_complete_channel("events", opts) is False                       # Events always needs the event
    assert is_complete_channel("events:CS Summit", opts) is True
    assert is_complete_channel("other", opts) is False
    assert is_complete_channel("", opts) is False
    assert is_complete_channel("unknown_channel", opts) is False
    assert is_complete_channel("reddit_ads") is False                         # no option list given -> strict


def test_overall_report_counts_shared_account_deals_only_with_a_marketing_prospect():
    from sqlalchemy.dialects import postgresql

    from app.api.v1.endpoints.marketing import _marketing_deal_clause

    sql = str(_marketing_deal_clause().compile(dialect=postgresql.dialect()))
    # flagged deals and marketing-only accounts still count...
    assert "is_marketing_lead IS true" in sql and "lead_origin" in sql
    # ...a shared account's deal needs a marketing-marked stakeholder prospect
    assert "marketing_shared_at IS NOT NULL" in sql
    assert "deal_contacts" in sql


def test_overall_report_statement_compiles_with_the_new_clause():
    from sqlalchemy.dialects import postgresql

    from app.api.v1.endpoints.marketing import _overall_stmt

    sql = str(_overall_stmt(30, ["demo_done"]).compile(dialect=postgresql.dialect()))
    assert "deal_contacts" in sql and "company_stage_milestones" in sql


def test_reminder_email_list_adds_the_assigned_ae_and_sdr_once():
    from app.services.marketing_assignment_reminders import REMINDER_RECIPIENTS, reminder_email_list

    result = reminder_email_list(["Rep@Beacon.li", "john@beacon.li", "rep@beacon.li", ""])
    assert result == [*REMINDER_RECIPIENTS, "Rep@Beacon.li"]
    assert reminder_email_list([]) == REMINDER_RECIPIENTS
