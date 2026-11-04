"""A deal email never copies the person sending it (copies.py): Sandeep, the AE and the SDR on a deal, was copied on his own intro."""
from __future__ import annotations

import uuid

from gtm.modules.dealcycle import copies, drafts, intake
from gtm.modules.dealcycle.vocabulary import SENT
from gtm.modules.outreach.models import OutreachInboxRecord
from tests.gtm.deal_cycle_helpers import FakeTokens, FakeWorkspace
from tests.gtm.test_gtm_deal_cycle import NOW, allow, connected, scene
from tests.gtm.test_gtm_outreach_sending import FakeGmail


def _alias(actor, address):
    return OutreachInboxRecord(id=uuid.uuid4(), user_id=actor.user_id, email=address, send_as_address=address, kind="alias", domain=address.split("@")[1], status="active", warmup_started_at=NOW, created_at=NOW, updated_at=NOW)


async def test_the_ae_who_is_also_the_sdr_isnt_copied_on_their_own_intro_and_it_goes_with_no_cc(db_session, monkeypatch):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    deal.sdr_id = deal.assigned_to_id
    db_session.add(_alias(ae, "ada@trybeacon.co"))
    await connected(db_session, ae)
    await allow(monkeypatch, "dana@acme.example")
    # The agent echoes the team back, in any case, and with the send-as alias too.
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "cc": [ae.email.upper(), "ADA@trybeacon.co"], "subject": "Tuesday", "body": "Hi Dana"}, NOW)
    assert draft.sender_id == ae.user_id and draft.cc_emails == []
    await drafts.approve(db_session, ae, draft.id, NOW)
    gmail = FakeGmail()
    assert (await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW))["sent"] == 1
    assert draft.status == SENT and gmail.sent[0]["message"]["Cc"] is None


async def test_an_sdrs_send_still_copies_the_ae_and_never_the_sdr(db_session):
    ae, sdr, _, deal = await scene(db_session)
    db_session.add(_alias(sdr, "sam@trybeacon.co"))
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "cc": [sdr.email, "sam@trybeacon.co", "lee@acme.example"], "subject": "Tuesday", "body": "Hi Dana"}, NOW)
    assert draft.sender_id == sdr.user_id and draft.cc_emails == ["lee@acme.example", ae.email.lower()]


async def test_an_aes_own_email_copies_the_sdr_and_not_the_ae(db_session):
    ae, sdr, _, deal = await scene(db_session)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "cc": [ae.email, sdr.email], "subject": "Notes", "body": "Hi Dana"}, NOW)
    assert draft.sender_id == ae.user_id and draft.cc_emails == [sdr.email.lower()]


async def test_a_rep_adding_themselves_while_editing_isnt_kept(db_session):
    ae, sdr, _, deal = await scene(db_session)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": "Hi Dana"}, NOW)
    await drafts.edit(db_session, sdr, draft.id, drafts.CycleDraftEdit(cc=[sdr.email, ae.email, "lee@acme.example"]), NOW)
    assert draft.cc_emails == [ae.email.lower(), "lee@acme.example"]


async def test_when_the_ae_takes_over_the_sdrs_draft_they_come_off_its_cc(db_session, monkeypatch):
    ae, sdr, _, deal = await scene(db_session)
    await connected(db_session, ae)
    await allow(monkeypatch, "dana@acme.example")
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": "Hi Dana"}, NOW)
    assert draft.cc_emails == [ae.email.lower()]
    deal.sdr_id = None
    await drafts.approve(db_session, ae, draft.id, NOW)
    gmail = FakeGmail()
    assert (await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW))["sent"] == 1
    assert draft.sender_id == ae.user_id and draft.cc_emails == [] and gmail.sent[0]["message"]["Cc"] is None


async def test_own_addresses_are_the_login_each_mailbox_and_each_alias(db_session):
    ae, _, _, _ = await scene(db_session, with_sdr=False)
    await connected(db_session, ae)
    db_session.add(_alias(ae, "Ada@TryBeacon.co"))
    await db_session.flush()
    assert await copies.own_addresses(db_session, ae.user_id) == {ae.email.lower(), "ada@trybeacon.co"}
    assert await copies.own_addresses(db_session, None) == set()
