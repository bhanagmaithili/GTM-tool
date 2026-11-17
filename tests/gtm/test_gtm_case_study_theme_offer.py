"""D39-1 and D39-2: the case-study chain is Harika -> account owner -> client step -> head, and the theme request of a case-study sequence offers only customers whose case-study permission is in force."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from gtm.modules.advocacy import case_study_clients
from gtm.modules.content import suggested
from gtm.modules.content_sequences import runner
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_client_permissions_chain import URL, _customer, _grant, _marketer
from tests.gtm.test_gtm_content_sequence_agent import _on, _setup

STEPS = [{"kind": "theme_request", "offset_days": 0}, {"kind": "agent", "label": "Draft the case study", "offset_days": 1, "agent": "pipeline"}, {"kind": "review", "offset_days": 2}]
THEME_TASK = "SELECT description FROM tasks WHERE title LIKE 'Give the theme for%' ORDER BY created_at"


def test_the_case_study_chain_runs_writer_owner_client_then_head():
    steps = suggested.TEMPLATES["case_study"]
    assert [(who, optional) for _, who, optional, _ in steps] == [("author", False), ("account_owner", False), ("client", True), ("head", False)]


async def test_only_customers_with_a_case_study_permission_in_force_are_offered(api, db_session):
    _, mine = await _marketer(db_session)
    now_day = utc_now_naive().date()
    granted, expired, asked, other_kind = [await _customer(db_session, name=n) for n in ("Encore Co", "Old Co", "Asked Co", "Logo Co")]
    for account, over in ((granted, {}), (expired, {"granted_on": str(now_day - timedelta(days=400)), "expires_on": str(now_day - timedelta(days=2))}), (asked, {"status": "requested", "evidence_url": None, "granted_by_name": None}), (other_kind, {"kind": "logo"})):
        assert (await api.post(URL, headers=mine, json=_grant(account, **over))).status_code in (200, 201)
    await db_session.commit()
    assert await case_study_clients.names(db_session) == ["Encore Co"]
    assert "Encore Co" in case_study_clients.sentence(["Encore Co"]) and "none yet" in case_study_clients.sentence([])


async def test_the_theme_task_of_a_case_study_sequence_lists_them_and_other_sequences_are_unchanged(api, db_session):
    sid, _, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    account = await _customer(db_session, name="Encore Co")
    assert (await api.post(URL, headers=mine, json=_grant(account))).status_code in (200, 201)
    await db_session.execute(text("UPDATE content_sequences SET piece_kind = 'case_study' WHERE id = :id"), {"id": sid})
    await db_session.commit()
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    description = (await db_session.execute(text(THEME_TASK))).scalars().all()
    assert len(description) == 1 and "Encore Co" in description[0]


async def test_a_post_sequence_theme_task_has_no_customer_list(api, db_session):
    sid, _, mine, _, admin = await _setup(api, db_session, STEPS)
    await _on(api, admin, agent_on=False)
    account = await _customer(db_session, name="Encore Co")
    assert (await api.post(URL, headers=mine, json=_grant(account))).status_code in (200, 201)
    await db_session.commit()
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    description = (await db_session.execute(text(THEME_TASK))).scalars().all()
    assert all("Encore Co" not in (d or "") for d in description)
