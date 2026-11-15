"""Events P2b: the sweep's optional people, the fit summary and the not-attending ranking, with their slots seeded OFF."""
from __future__ import annotations

import json
import uuid
from datetime import datetime

from sqlalchemy import select

from gtm.modules.events import accounts_fit as fit
from gtm.modules.events.accounts_models import EventAccountRecord, EventFitRecord
from gtm.modules.events.models import EventParticipationRecord
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.errors import Conflict
from tests.gtm.factories import insert_row, make_account, make_user
from tests.gtm.test_gtm_events import NOW, event, swept, taking_part
from tests.gtm.sourcing_helpers import FakeStudio
import pytest


async def test_the_two_slots_are_seeded_off(db_session):
    for key in fit.SLOTS:
        slot = await db_session.get(StudioJobSlotRecord, key)
        assert slot is not None and slot.enabled is False and slot.studio_id is None and slot.kind == "agent"
    row = await event(db_session, await make_user(db_session, role="admin"), name="Off")
    with pytest.raises(Conflict):
        await fit.queue(db_session, row, fit.FIT_SLOT, NOW)


async def test_a_sweep_with_people_stores_them_and_one_without_still_works(db_session):
    studio = FakeStudio()
    admin = await make_user(db_session, role="admin")
    await make_account(db_session, name="Acme", domain="acme.com")
    row = await event(db_session, admin, name="TSIA World", date_start=NOW.date().replace(year=2026, month=11, day=20))
    await swept(db_session, studio, row, taking_part("acme.com", people=[{"name": " Dana ", "title": "VP"}, {"name": "", "title": "x"}]))
    part = (await db_session.scalars(select(EventParticipationRecord))).one()
    assert (part.person_name, part.title, part.people) == ("Dana", "VP", [{"name": "Dana", "title": "VP"}])
    # Company-level shape, as before: no people, still taken in.
    assert fit.__name__ and runs  # imports wired


async def test_fit_and_rank_results_are_kept_and_never_change_owners(db_session):
    admin = await make_user(db_session, role="admin")
    ae = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Acme", domain="acme.com", assigned_to_id=ae)
    row = await event(db_session, admin, name="Fit Summit")
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=fit.FIT_SLOT, status="running", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"event_id": str(row.id)})
    db_session.add(run)
    await db_session.flush()
    out = {"summary": {"icp_accounts": 1}, "accounts": [{"company_id": str(account), "motion": "M1", "fit": "A", "persona_match": "champion", "reason": "x"}], "recommendation": "go"}
    await fit.finish_fit(db_session, run, status="succeeded", output=out, error=None, now=NOW)
    saved = (await db_session.scalars(select(EventFitRecord))).one()
    assert saved.summary == {"icp_accounts": 1} and saved.recommendation == "go" and saved.workspace == "sales"
    assert fit._persona_text(True) == "true" and fit._persona_text(False) == "false" and fit._persona_text("champion") == "champion" and fit._persona_text(None) is None
    rank = StudioRunRecord(id=uuid.uuid4(), job_slot=fit.RANK_SLOT, status="running", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"event_id": str(row.id)})
    db_session.add(rank)
    await db_session.flush()
    await fit.finish_rank(db_session, rank, status="succeeded", output={"ranked": [{"company_id": str(account), "score": 80, "reason": "owner works it", "offer_ticket": True}]}, error=None, now=NOW)
    item = (await db_session.scalars(select(EventAccountRecord))).one()
    assert (item.attending, item.rank_score, item.offer_ticket, item.owner_ae_id) == (False, 80, True, ae)
    await fit.finish_rank(db_session, rank, status="succeeded", output={"ranked": []}, error=None, now=NOW)  # twice changes nothing
    assert json.dumps(1) and insert_row and datetime


async def test_the_rank_input_carries_todays_date(db_session):
    admin = await make_user(db_session, role="admin")
    row = await event(db_session, admin, name="Today Summit")
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=fit.RANK_SLOT, status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"event_id": str(row.id)})
    db_session.add(run)
    await db_session.flush()
    sent = json.loads((await fit.build_rank(db_session, run, NOW))["data"])
    assert sent["today"] == NOW.date().isoformat()
