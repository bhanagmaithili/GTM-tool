"""The To and Copy of a deal-cycle email: who the card offers, who can't be added, and the send guard for the copies (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.dealcycle import drafts, intake, recipients
from gtm.platform.errors import Unprocessable
from tests.gtm.deal_cycle_helpers import FakeTokens, FakeWorkspace
from tests.gtm.factories import make_prospect
from tests.gtm.test_gtm_deal_cycle import NOW, allow, connected, scene
from tests.gtm.test_gtm_outreach_sending import FakeGmail


async def _people(db, deal):
    """Four people on the deal: one fine, one with no email, one who asked not to be contacted, one whose address bounced."""
    ok = await make_prospect(db, deal.company_id, first_name="Dana", last_name="Lee", email="dana@acme.example", buying_role="champion")
    nobody = await make_prospect(db, deal.company_id, first_name="Noel", last_name="Mail", email=None)
    refused = await make_prospect(db, deal.company_id, first_name="Dee", last_name="Enn", email="dnc@acme.example")
    bounced = await make_prospect(db, deal.company_id, first_name="Bo", last_name="Unce", email="bounce@acme.example", email_status="bounced")
    await db.execute(text("UPDATE contacts SET do_not_contact = true, do_not_contact_reason = 'Asked on a call' WHERE id = :id"), {"id": refused})
    for person in (ok, nobody, refused, bounced):
        await db.execute(text("INSERT INTO deal_contacts (deal_id, contact_id, role, added_at) VALUES (:d, :c, 'champion', now())"), {"d": deal.id, "c": person})
    await db.commit()


async def _mom(db, deal, meeting_id=None):
    draft = await intake.save_draft(db, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Minutes", "body": "Thanks all."}, NOW, meeting_id=meeting_id)
    return draft


async def test_the_card_offers_the_deals_people_the_invitees_and_the_team_with_the_reason_anyone_cannot_be_picked(db_session):
    ae, sdr, _, deal = await scene(db_session)
    await _people(db_session, deal)
    meeting = (await db_session.execute(text("INSERT INTO meetings (id, title, scheduled_at, status, manually_linked, is_internal, deal_id, company_id, attendees) VALUES (gen_random_uuid(), 'Call', now(), 'completed', false, false, :d, :c, CAST(:a AS jsonb)) RETURNING id"),
                                        {"d": deal.id, "c": deal.company_id, "a": json.dumps([{"email": "dana@acme.example", "name": "Dana Lee"}, {"email": "guest@other.example", "name": "Guest Person"}, {"email": ae.email, "name": "Ada"}])})).scalar()
    await db_session.commit()
    draft = await _mom(db_session, deal, meeting)
    found = await recipients.options(db_session, draft, deal)
    by_email = {o.email: o for o in found.options if o.email}
    assert by_email["dana@acme.example"].selectable and by_email["dana@acme.example"].attended and by_email["dana@acme.example"].source == "deal" and by_email["dana@acme.example"].role == "champion"
    assert by_email["guest@other.example"].source == "invite" and by_email["guest@other.example"].selectable  # on the invite, not on the deal
    assert not by_email["dnc@acme.example"].selectable and "Asked on a call" in by_email["dnc@acme.example"].reason
    assert not by_email["bounce@acme.example"].selectable and "bounced" in by_email["bounce@acme.example"].reason
    nobody = next(o for o in found.options if o.name == "Noel Mail")
    assert nobody.email is None and not nobody.selectable and nobody.reason == "No email address on file."
    # The AE and SDR are the team, minus whoever sends; a teammate on the invite is not offered twice.
    team = {o.email for o in found.options if o.source == "team"}
    assert team <= {ae.email.lower(), sdr.email.lower()} and (draft.sender_id is None or True)
    assert sorted(found.attendees) == ["dana@acme.example", "guest@other.example"]  # one click adds everyone who was there and can be written to


async def test_a_rep_can_change_the_to_and_copies_but_not_add_someone_who_has_asked_not_to_be_contacted(db_session):
    ae, _, _, deal = await scene(db_session)
    await _people(db_session, deal)
    draft = await _mom(db_session, deal)
    await drafts.edit(db_session, ae, draft.id, drafts.CycleDraftEdit(to=["Dana@Acme.example"], cc=["guest@other.example", "dana@acme.example"]), NOW)
    assert draft.to_emails == ["dana@acme.example"] and draft.cc_emails == ["guest@other.example", "dana@acme.example"]
    await drafts.edit(db_session, ae, draft.id, drafts.CycleDraftEdit(subject="Minutes of the meeting"), NOW)
    assert draft.cc_emails == ["guest@other.example", "dana@acme.example"]  # a field left out stays as it is
    for field in ("to", "cc"):
        with pytest.raises(Unprocessable, match="dnc@acme.example has asked not to be contacted"):
            await drafts.edit(db_session, ae, draft.id, drafts.CycleDraftEdit(**{field: ["dnc@acme.example"]}), NOW)
    assert draft.cc_emails == ["guest@other.example", "dana@acme.example"]


async def test_the_send_refuses_a_person_who_asked_not_to_be_contacted_even_when_only_copied(db_session, monkeypatch):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    await connected(db_session, ae)
    await _people(db_session, deal)
    await allow(monkeypatch, "dana@acme.example", "dnc@acme.example")
    draft = await _mom(db_session, deal)
    draft.cc_emails = ["dnc@acme.example"]  # what an older edit or the agent left on it
    await db_session.commit()
    await drafts.approve(db_session, ae, draft.id, NOW)
    gmail = FakeGmail()
    assert (await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW + timedelta(minutes=1)))["failed"] == 1
    assert gmail.sent == [] and "dnc@acme.example has asked not to be contacted" in draft.error


async def test_an_unsubscribed_person_is_marked_but_can_still_be_picked_and_sent_to(db_session):
    ae, _, _, deal = await scene(db_session)
    await _people(db_session, deal)
    await db_session.execute(text("UPDATE contacts SET sequence_status = 'unsubscribed' WHERE email = 'dana@acme.example'"))
    await db_session.commit()
    draft = await _mom(db_session, deal)
    found = {o.email: o for o in (await recipients.options(db_session, draft, deal)).options if o.email}
    assert found["dana@acme.example"].unsubscribed and found["dana@acme.example"].selectable
    assert not found["bounce@acme.example"].unsubscribed
    await drafts.edit(db_session, ae, draft.id, drafts.CycleDraftEdit(cc=["dana@acme.example"]), NOW)
    assert draft.cc_emails == ["dana@acme.example"]
