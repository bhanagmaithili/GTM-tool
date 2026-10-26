"""Report recipients are validated when saved and skipped when malformed.

A bad address (the Settings box once turned "a@x.com, b@y.com" into
"a@x.comb@y.com") used to be stored as-is; every 15-minute tick then failed
its Gmail send and retried the report until midnight.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.core.report_recipients import (
    ReportRecipientDefaults,
    default_team_activity_report_recipients,
    default_weekly_digest_recipients,
    is_valid_report_recipient,
    normalize_recipient_input,
    parse_recipient_list,
)
from app.models.settings import (
    SalesReportSettingsUpdate,
    TeamActivityReportSettingsUpdate,
    WeeklyDigestSettingsUpdate,
)
from app.services import report_delivery


@pytest.mark.parametrize(
    "address",
    ["a@x.comb@y.com", "name@beacon", "Annie <annie@beacon.li>", "", "   ", None, 42],
)
def test_malformed_addresses_are_invalid(address):
    assert not is_valid_report_recipient(address)


@pytest.mark.parametrize("address", ["sarthak@beacon.li", "a.b+tag@beaconli.co", " Padded@Beacon.li "])
def test_real_addresses_are_valid(address):
    assert is_valid_report_recipient(address)


def test_input_is_trimmed_lowercased_and_deduplicated():
    assert normalize_recipient_input([" A@Beacon.li", "a@beacon.li", "", "b@beacon.li"]) == [
        "a@beacon.li",
        "b@beacon.li",
    ]
    assert normalize_recipient_input(None) is None


@pytest.mark.parametrize(
    "model", [SalesReportSettingsUpdate, WeeklyDigestSettingsUpdate, TeamActivityReportSettingsUpdate]
)
def test_settings_save_rejects_a_malformed_address_by_name(model):
    with pytest.raises(ValidationError) as exc:
        model(recipients=["ok@beacon.li", "a@x.comb@y.com"])
    assert "a@x.comb@y.com" in str(exc.value)
    with pytest.raises(ValidationError):
        model(nonprod_recipients=["not-an-address"])
    assert model(recipients=["OK@beacon.li"]).recipients == ["ok@beacon.li"]


def test_default_lists_are_unchanged():
    assert default_weekly_digest_recipients() == [
        "vaisakh@beacon.li",
        "raghav@beacon.li",
        "maithili@beacon.li",
        "avinash@beacon.li",
        "annie@beacon.li",
    ]
    assert default_team_activity_report_recipients() == ["maithili@beacon.li", "sarthak@beacon.li"]


def test_default_lists_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("TEAM_ACTIVITY_REPORT_DEFAULT_RECIPIENTS", " Ops@Beacon.li, ops@beacon.li ,lead@beacon.li")
    assert parse_recipient_list(ReportRecipientDefaults().TEAM_ACTIVITY_REPORT_DEFAULT_RECIPIENTS) == [
        "ops@beacon.li",
        "lead@beacon.li",
    ]


def test_report_modules_use_the_configured_defaults():
    from app.services import team_activity_report, weekly_digest

    assert weekly_digest.DEFAULT_WEEKLY_DIGEST_SETTINGS["recipients"] == default_weekly_digest_recipients()
    assert team_activity_report.DEFAULT_TEAM_ACTIVITY_REPORT_SETTINGS["recipients"] == (
        default_team_activity_report_recipients()
    )
    assert weekly_digest.DEFAULT_WEEKLY_DIGEST_SETTINGS["nonprod_recipients"] == ["sarthak@beacon.li"]


def _sender_row():
    return SimpleNamespace(
        report_sender_email="sender@beacon.li",
        report_sender_connected_email="sender@beacon.li",
        report_sender_token_data={"token": "t"},
        report_sender_last_error=None,
    )


async def test_delivery_skips_malformed_address_without_calling_gmail(monkeypatch):
    row = _sender_row()
    session = SimpleNamespace(get=AsyncMock(return_value=row), add=lambda _r: None, commit=AsyncMock())
    send = AsyncMock(return_value=({"status": "sent", "id": "m1"}, row.report_sender_token_data))
    monkeypatch.setattr(report_delivery, "send_gmail_email", send)
    seen: list[dict] = []

    async def on_result(entry):
        seen.append(entry)

    results = await report_delivery.deliver_report(
        session,
        recipients=["good@beacon.li", "a@x.comb@y.com"],
        subject="Report",
        body="Body",
        html_body=None,
        from_name="Beacon CRM",
        on_result=on_result,
    )

    assert send.await_count == 1
    assert [r["status"] for r in results] == ["sent", report_delivery.INVALID_RECIPIENT_STATUS]
    assert results[1]["permanent"] is True
    assert seen == results  # progress callback ran after each recipient
    assert "a@x.comb@y.com" in row.report_sender_last_error


def test_gmail_invalid_to_header_is_permanent_but_quota_is_not():
    assert report_delivery.is_permanent_failure(
        {"status": "failed", "status_code": 400, "error": '{"message": "Invalid To header"}'}
    )
    assert not report_delivery.is_permanent_failure({"status": "failed", "status_code": 429, "error": "rate"})
    assert not report_delivery.is_permanent_failure({"status": "failed", "error": "timeout"})
    assert report_delivery.is_covered({"status": "sent"})
