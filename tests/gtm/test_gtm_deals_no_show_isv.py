"""Feedback items 4 and 5: No Show as a reason for a move back to Reprospect, and the ISV and tags on a deal."""
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select

from app.api.v1.endpoints import deals as classic
from app.services.deal_stage_history import CLOSE_REASONS
from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.stage_notes import StageNoteIn, StageNoteRecord
from gtm.modules.deals.vocabulary import CLOSE_REASONS as SEEDED_REASONS, ENTITY
from gtm.platform import picklists
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

NOW = datetime.utcnow()
WHY = "Nobody joined the discovery call; we waited fifteen minutes."


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(classic, "_check_meddpicc", AsyncMock())
    monkeypatch.setattr(classic, "record_deal_stage_milestone", AsyncMock())


async def deal_at(session, stage="demo_done", **columns):
    company = await make_account(session, name="Acme", domain="acme.com")
    return await make_deal(session, company, name="Acme - Beacon", stage=stage, stage_entered_at=NOW - timedelta(days=30), **columns)


def as_admin(user_id):
    return SimpleNamespace(id=user_id, name="Rep", email="rep@beacon.li", role="admin", is_admin=True)


@pytest.mark.parametrize("reason", ["no_show", "other"])
async def test_a_deal_goes_back_to_reprospect_with_no_show_or_other_and_its_own_words(db_session, reason):
    user = await make_user(db_session, role="admin")
    deal = await deal_at(db_session)
    note = StageNoteIn(note=WHY, reason_category=reason, keep_watching="yes")
    await classic.move_stage(deal, classic.DealStageMoveRequest(stage="reprospect", stage_note=note), db_session, as_admin(user), MagicMock())
    found = await db_session.get(DealRecord, deal, populate_existing=True)
    saved = (await db_session.scalars(select(StageNoteRecord).where(StageNoteRecord.deal_id == deal))).one()
    assert found.stage == "reprospect"
    assert (saved.from_stage, saved.to_stage, saved.reason_category, saved.note) == ("demo_done", "reprospect", reason, WHY)


async def test_no_show_is_a_close_reason_everywhere_the_code_checks_one(db_session):
    assert "no_show" in CLOSE_REASONS
    assert {option.value for option in SEEDED_REASONS} == set(CLOSE_REASONS)
    assert "No Show" in {option.label for option in await picklists.options(db_session, ENTITY, "close_reason")}


async def test_a_workspace_that_saved_the_reasons_before_still_gets_no_show(db_session):
    older = [option.model_dump() for option in SEEDED_REASONS if option.value != "no_show"]
    older[0]["label"] = "Money"
    db_session.add(picklists.PicklistRow(entity=ENTITY, field="close_reason", options=older, updated_at=NOW))
    await db_session.flush()
    shown = await picklists.options(db_session, ENTITY, "close_reason")
    assert shown[0].label == "Money"
    assert shown[-1].value == "no_show" and shown[-1].label == "No Show"


async def test_isv_and_tags_are_saved_on_the_deal_and_read_back(api, db_session):
    user = await make_user(db_session, role="admin")
    deal = await deal_at(db_session, tags=["junk_marketing_lead"], qualification={"close_reason": "pricing"})
    await classic.update_deal(deal, classic.DealUpdate(qualification={"isv": "Salesforce"}, tags=["junk_marketing_lead", "Renewal risk"]), db_session, as_admin(user))
    body = (await api.get(f"/api/v2/deals/{deal}", headers=bearer(token_for(user, "admin")))).json()
    assert body["isv"] == "Salesforce" and body["tags"] == ["junk_marketing_lead", "Renewal risk"]
    assert body["close_reason"] == "pricing"  # the merge leaves the rest of the qualification alone
    options = (await api.get("/api/v2/deals/options", headers=bearer(token_for(user, "admin")))).json()
    assert "Renewal risk" in options["tags"]
    await classic.update_deal(deal, classic.DealUpdate(qualification={"isv": None}), db_session, as_admin(user))
    body = (await api.get(f"/api/v2/deals/{deal}", headers=bearer(token_for(user, "admin")))).json()
    assert body["isv"] is None and body["close_reason"] == "pricing"
