"""The lead forms card says what it found, in plain words; the dry run can look 1, 7 or 30 days back and counts even while the switch is off; test leads are never added."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from gtm.modules.intake import automation, linkedin_pull
from gtm.modules.intake.linkedin_pull import FakeClient, FormInfo, FormResponse
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.tool_sync import linkedin_leads_spec as spec_mod
from gtm.modules.tool_sync import pull_window, service
from gtm.platform.errors import Unprocessable

SINCE = datetime(2026, 11, 13, tzinfo=UTC)


def _client():
    forms = [FormInfo(id=f"f{i}", name=f"Form {i}", campaign="C") for i in range(1, 8)]
    resp = {f"f{i}": [FormResponse(id=f"r{i}{j}", submitted_at="2026-11-16", answers={"Email": f"p{i}{j}@notes-{i}.test", "First name": "P", "Company": f"Notes {i}"}) for j in range(i)] for i in range(1, 8)}
    resp["f1"].append(FormResponse(id="t1", answers={"Email": "test@notes.test"}, test=True))
    return FakeClient(forms, resp)


async def test_switch_off_dry_run_counts_and_says_so_and_adds_nothing(db_session):
    token = pull_window.IS_DRY.set(True)
    try:
        got = await spec_mod._pull(db_session, _client(), SINCE.date())
    finally:
        pull_window.IS_DRY.reset(token)
    text = " ".join(got["notes"])
    assert "since 13 Nov 2026 00:00 UTC" in text and "Switch off: 'Pull LinkedIn lead form leads'" in text
    assert "7 lead forms read, 28 responses in that time" in text and "count only" in text and "1 test lead" in text
    assert "and 2 more forms" in text and text.count(" response") >= 5
    assert (await db_session.scalars(select(Lead).where(Lead.channel.like("linkedin_ads:%")))).all() == []


async def test_real_run_with_the_switch_off_reads_nothing(db_session):
    got = await spec_mod._pull(db_session, _client(), SINCE.date())
    assert got["pull_switch_off"] == 1 and "a run adds nothing" in " ".join(got["notes"]) and "forms" not in got


async def test_on_says_new_versus_already_in_the_inbox_and_skips_tests(db_session):
    cfg = await automation.load(db_session)
    cfg.linkedin_pull_on = True
    await db_session.commit()
    first = await spec_mod._pull(db_session, _client(), SINCE.date())
    assert first["leads_new"] == 28 and "28 new (added as leads)" in " ".join(first["notes"])
    await db_session.commit()
    again = await spec_mod._pull(db_session, _client(), SINCE.date())
    assert again["leads_new"] == 0 and "28 already in the inbox (including any uploaded from the lead form CSV)" in " ".join(again["notes"])
    assert (await db_session.scalars(select(Lead).where(Lead.email == "test@notes.test"))).all() == []


def test_dry_period_only_accepts_the_offered_windows():
    today = datetime.now(UTC).date()
    spec = service.spec_of("linkedin_leads")
    assert pull_window.dry_period(spec, today, None, today - timedelta(days=1)) == today - timedelta(days=1)
    assert pull_window.dry_period(spec, today, 30, today) == today - timedelta(days=30)
    with pytest.raises(Unprocessable):
        pull_window.dry_period(spec, today, 5, today)
    assert pull_window.dry_period(service.spec_of("linkedin_ads"), today, 30, today - timedelta(days=1)) == today - timedelta(days=1)


def test_recorded_notes_stay_apart_from_the_numbers():
    kept = pull_window.kept({"leads_new": 2.0, "forms": 3.0, "written": 1.0}, ["Looks at x."])
    assert kept == {"leads_new": 2.0, "forms": 3.0, "notes": ["Looks at x."]}
    assert pull_window.run_fields(kept) == {"counts": {"leads_new": 2.0, "forms": 3.0}, "notes": ["Looks at x."]}
    assert pull_window.run_fields(None) == {"counts": {}, "notes": []}
