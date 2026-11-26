"""One email for both pods (Rakesh, 25 Nov 2026): the US pod's email carries a US section and an India section on the US sales day, goes to both lists once each,
and the India pod's own scheduled send is paused while that is on. Classic report only. No database."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.services import us_pod_call_report as pod

NOW = datetime(2026, 10, 24, 2, 0, tzinfo=timezone.utc)  # Sat 07:30 IST


def _report(label: str, rep: str) -> dict:
    return {
        "report_type": "daily", "pod_label": label, "timezone": "Asia/Kolkata", "report_date": "2026-10-23", "period_start": "2026-10-23", "period_end": "2026-10-23",
        "rows": [{"rep_name": rep, "calls": 5, "connected_calls": 1, "meetings_booked_calls": 0, "not_answered": 4, "callback": 0, "failed": 0, "avg_calls_last_7_days": 4, "duration_minutes": 2, "unique_contacts": 5, "flags": []}],
        "totals": {}, "call_details": [],
    }  # fmt: skip


def _settings(**fields) -> dict:
    return pod.normalize_sales_report_settings({"enabled": True, "recipients": ["a@x.com", "b@x.com"], "include_india": True, **fields})


def test_the_switch_is_off_until_someone_turns_it_on():
    assert pod.normalize_sales_report_settings({})["include_india"] is False
    assert pod.normalize_sales_report_settings({"include_india": True})["include_india"] is True


def test_the_second_section_leaves_out_the_counting_notes_so_they_appear_once():
    report = _report("India Pod", "Dyuthith")
    assert "Counting logic" in pod._render_report_html(report) and "Counting logic" not in pod._render_report_html(report, with_logic=False)


async def test_it_merges_only_while_the_us_pod_is_on_the_classic_report(monkeypatch):
    from gtm.modules.reports import settings as rebuilt

    engine = {"value": ("classic", None)}
    monkeypatch.setattr(rebuilt, "record", AsyncMock(return_value=SimpleNamespace()))
    monkeypatch.setattr(rebuilt, "engine_of", lambda row, key: engine["value"])
    assert await pod.merges_india(None, _settings()) is True
    assert await pod.merges_india(None, _settings(include_india=False)) is False
    engine["value"] = ("new", None)  # the US pod was switched to the rebuilt report, which has no India section
    assert await pod.merges_india(None, _settings()) is False


async def test_the_one_email_goes_to_both_lists_each_person_once(monkeypatch):
    india = pod.normalize_sales_report_settings({"recipients": ["b@x.com", "d@x.com"]}, defaults=pod.INDIA_DEFAULT_SALES_REPORT_SETTINGS)

    async def load(_session, key="sales_report", defaults=None):
        return india if key == "india_sales_report" else _settings()

    monkeypatch.setattr(pod, "load_sales_report_settings", load)
    monkeypatch.setattr(pod, "is_production_environment", lambda: True)
    assert await pod.combined_recipients(None, _settings()) == ["a@x.com", "b@x.com", "d@x.com"]


async def test_the_email_has_a_us_section_and_an_india_section_built_on_the_us_sales_day(monkeypatch):
    built, delivered = [], {}

    async def build(_session, *, report_type, report_date, period_start, period_end, report_settings, reps):
        built.append((report_type, report_date, report_settings["cutoff_timezone"], reps is pod.INDIA_POD_REPS))
        return _report("India Pod" if reps is pod.INDIA_POD_REPS else "US Pod", "Dyuthith" if reps is pod.INDIA_POD_REPS else "Jacob")

    async def deliver(_session, **kwargs):
        delivered.update(kwargs)
        return [{"to": to, "status": "sent"} for to in kwargs["recipients"]]

    monkeypatch.setattr(pod, "load_sales_report_settings", AsyncMock(return_value=_settings()))
    monkeypatch.setattr(pod, "build_us_pod_period_call_report", build)
    monkeypatch.setattr(pod, "merges_india", AsyncMock(return_value=True))
    monkeypatch.setattr(pod, "combined_recipients", AsyncMock(return_value=["a@x.com", "b@x.com", "d@x.com"]))
    monkeypatch.setattr(pod, "is_production_environment", lambda: True)
    monkeypatch.setattr(pod, "rebuilt_email", AsyncMock(return_value=None))
    monkeypatch.setattr(pod, "deliver_report", deliver)
    result = await pod.send_us_pod_call_report_email(None, None, report_type="daily")
    assert delivered["subject"] == "US & India Pod Daily Call Report - 2026-10-23"
    assert delivered["recipients"] == ["a@x.com", "b@x.com", "d@x.com"]
    html = delivered["html_body"]
    assert "US Pod Daily Call Report" in html and "India Pod Daily Call Report" in html and "Jacob" in html and "Dyuthith" in html
    assert html.index("US Pod Daily Call Report") < html.index("India Pod Daily Call Report") and html.count("Counting logic") == 1
    assert html.index("India Pod Daily Call Report") < html.index("Counting logic")  # the notes come after both pods, not between them
    assert delivered["body"].count("Counting logic") == 1 and delivered["body"].index("Dyuthith") < delivered["body"].index("Counting logic")  # the same in the plain-text email
    assert "Jacob" in delivered["body"] and "Dyuthith" in delivered["body"] and result["sections"] == ["US Pod", "India Pod"]
    # the India rows were built with the US pod's settings (its sales day), on the India roster
    assert built == [("daily", None, "Asia/Kolkata", False), ("daily", None, "Asia/Kolkata", True)]


async def test_with_the_switch_off_the_email_is_the_us_pod_alone(monkeypatch):
    delivered = {}

    async def deliver(_session, **kwargs):
        delivered.update(kwargs)
        return [{"to": to, "status": "sent"} for to in kwargs["recipients"]]

    monkeypatch.setattr(pod, "load_sales_report_settings", AsyncMock(return_value=_settings(include_india=False)))
    monkeypatch.setattr(pod, "build_us_pod_period_call_report", AsyncMock(return_value=_report("US Pod", "Jacob")))
    monkeypatch.setattr(pod, "is_production_environment", lambda: True)
    monkeypatch.setattr(pod, "rebuilt_email", AsyncMock(return_value=None))
    monkeypatch.setattr(pod, "deliver_report", deliver)
    result = await pod.send_us_pod_call_report_email(None, None, report_type="daily")
    assert delivered["subject"] == "US Pod Daily Call Report - 2026-10-23" and delivered["recipients"] == ["a@x.com", "b@x.com"] and "sections" not in result


@asynccontextmanager
async def _task_session():
    yield SimpleNamespace(commit=AsyncMock())


async def test_the_india_pods_own_scheduled_send_is_paused_while_the_one_email_is_on(monkeypatch):
    import app.database
    from app.tasks import sales_reports

    monkeypatch.setattr(app.database, "task_session", _task_session)
    monkeypatch.setattr(pod, "load_sales_report_settings", AsyncMock(return_value=_settings()))
    monkeypatch.setattr(pod, "merges_india", AsyncMock(return_value=True))
    sent = AsyncMock()
    monkeypatch.setattr(pod, "send_us_pod_call_report_email", sent)
    done = await sales_reports._async_send_us_pod_call_report(config_key="india_sales_report", config_defaults=pod.INDIA_DEFAULT_SALES_REPORT_SETTINGS, reps=pod.INDIA_POD_REPS, pod_label="India Pod", now=NOW)
    assert done == {"status": "skipped", "reason": "included_in_us_report"} and not sent.called


async def test_with_the_switch_off_the_india_pod_sends_its_own_email_again(monkeypatch):
    import app.database
    from app.tasks import sales_reports

    monkeypatch.setattr(app.database, "task_session", _task_session)
    monkeypatch.setattr(pod, "load_sales_report_settings", AsyncMock(return_value=_settings(include_india=False, send_days=["sat"])))
    monkeypatch.setattr(pod, "merges_india", AsyncMock(return_value=False))
    done = await sales_reports._async_send_us_pod_call_report(config_key="india_sales_report", config_defaults=pod.INDIA_DEFAULT_SALES_REPORT_SETTINGS, reps=pod.INDIA_POD_REPS, pod_label="India Pod", now=NOW)
    assert done.get("reason") != "included_in_us_report"  # it went on to its own checks (the day, the time, the send)


def test_yash_is_neither_a_row_in_the_india_section_nor_on_the_default_list():
    assert "yash@beacon.li" not in {rep["email"] for rep in pod.INDIA_POD_REPS}
    assert "yash@beacon.li" not in pod.INDIA_POD_REPORT_RECIPIENTS and "yash@beacon.li" not in pod.INDIA_DEFAULT_SALES_REPORT_SETTINGS["recipients"]
