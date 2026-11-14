"""Partner-aware lookups (Partnerships end-to-end, group E2): a partner campaign's Re-enrich uses Partnerships' own prospecting slot, and the
sequence preview's example person comes from the sequence's own side. Sales behaves as before."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import update

from gtm.modules.enrichment import providers
from gtm.modules.prospect_runs import re_enrich
from gtm.modules.sequences import preview as sequence_preview
from gtm.modules.sequences.models import SequenceRecord
from gtm.modules.sequences.schemas import PreviewIn, StepIn
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from tests.gtm.factories import insert_row, make_account
from tests.gtm.test_gtm_outreach import company_for, enrolled, now, person, rep_actor, sequence_with
from tests.gtm.test_gtm_re_enrich import _admin

pytestmark = pytest.mark.asyncio
BODY = StepIn(kind="email", wait_amount=0, ai_draft=False, thread_reply=False, subject="Hello {{company}}", body="Hi {{first_name}} at {{company}}")


async def _turn(session, key: str, on: bool) -> None:
    slot = await session.get(StudioJobSlotRecord, key)
    slot.enabled, slot.webhook_sealed = on, "https://studio.example/webhook/x" if on else None
    await session.flush()


async def _partner_company(session, name: str) -> uuid.UUID:
    company = await make_account(session, name=name, domain=f"{name.lower()}{uuid.uuid4().hex[:4]}.com")
    await insert_row(session, "company_workspace", company_id=company, workspace="partner", partner_types="[]", platforms="[]", tier="A", motion="M3", source="test")
    return company


async def _campaign(session, rep: Actor, of: str) -> uuid.UUID:
    sequence = await sequence_with(session, rep, [BODY])
    await session.execute(update(SequenceRecord).where(SequenceRecord.id == sequence).values(workspace=of))
    await session.commit()
    return sequence


async def _fill(session, of: str):
    rep = await rep_actor(session)
    company = await (_partner_company(session, "Pcorp") if of == "partner" else company_for(session, rep, "Scorp"))
    sequence = await sequence_with(session, rep, [BODY])
    one = await person(session, rep, company, "Nophone")
    await enrolled(session, rep, sequence, one)
    await session.execute(update(SequenceRecord).where(SequenceRecord.id == sequence).values(workspace=of))
    await session.commit()
    workspace.scope(session, of)
    return rep, sequence


async def test_a_partner_campaign_re_enrich_checks_partnerships_slot_not_sales(db_session):
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, now(), apollo_fill_on=True)
    admin = await _admin(db_session)
    rep, sequence = await _fill(db_session, "partner")
    await _turn(db_session, "prospecting", True)
    await _turn(db_session, "partner.prospecting", False)
    assert (await re_enrich.plan(db_session, admin, sequence, ["phone"], now())).studio_ready is False  # Sales' slot being on does not make a partner campaign ready
    await _turn(db_session, "partner.prospecting", True)
    assert (await re_enrich.plan(db_session, admin, sequence, ["phone"], now())).studio_ready is True
    await _turn(db_session, "prospecting", False)
    assert (await re_enrich.plan(db_session, admin, sequence, ["phone"], now())).studio_ready is True  # and Sales' slot being off does not stop it


async def test_a_sales_campaign_re_enrich_still_uses_the_sales_slot_only(db_session):
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, now(), apollo_fill_on=True)
    admin = await _admin(db_session)
    rep, sequence = await _fill(db_session, "sales")
    await _turn(db_session, "partner.prospecting", True)
    await _turn(db_session, "prospecting", False)
    assert (await re_enrich.plan(db_session, admin, sequence, ["phone"], now())).studio_ready is False  # Partnerships' slot is not borrowed by Sales
    await _turn(db_session, "prospecting", True)
    assert (await re_enrich.plan(db_session, admin, sequence, ["phone"], now())).studio_ready is True


async def test_the_slot_lookup_the_enricher_tool_uses_for_each_side(db_session):
    from gtm.modules.prospect_runs import queueing

    await _turn(db_session, "prospecting", True)
    await _turn(db_session, "partner.prospecting", True)
    assert (await queueing.usable_slot(db_session, "new", "partner")).key == "partner.prospecting"
    assert (await queueing.usable_slot(db_session)).key == "prospecting"


async def _example(session, rep, sequence, of: str) -> str:
    workspace.scope(session, of)
    seen = await sequence_preview.preview(session, rep, sequence, PreviewIn())
    return seen.items[0].body or ""


async def _both_sides(session):
    rep = await rep_actor(session)
    sales_company = await company_for(session, rep, "Scorp")
    partner_company = await _partner_company(session, "Pcorp")
    await person(session, rep, sales_company, "Salesperson")
    await person(session, rep, partner_company, "Partnerperson")
    return rep


async def test_a_partner_sequences_example_person_is_a_partner_person(db_session):
    rep = await _both_sides(db_session)
    sequence = await _campaign(db_session, rep, "partner")
    assert "Partnerperson" in await _example(db_session, rep, sequence, "partner")


async def test_a_sales_sequences_example_person_is_a_sales_person(db_session):
    rep = await _both_sides(db_session)
    sequence = await _campaign(db_session, rep, "sales")
    assert "Salesperson" in await _example(db_session, rep, sequence, "sales")


async def test_with_only_the_other_sides_people_the_preview_uses_the_stand_in_name(db_session):
    rep = await rep_actor(db_session)
    only_sales = await company_for(db_session, rep, "Scorp")
    await person(db_session, rep, only_sales, "Salesperson")
    sequence = await _campaign(db_session, rep, "partner")
    text = await _example(db_session, rep, sequence, "partner")
    assert "Salesperson" not in text and "Ada" in text
