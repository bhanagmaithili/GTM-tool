"""Review asks (D40, A6-2, A6-4): who may be asked, the draft for the account owner, the tracked link, sending OFF by default, the one-to-one send once on, and the outcome audit. Written for the box to run later."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from gtm.modules.advocacy import review_ask
from gtm.modules.advocacy.models import AdvocacyAskRecord as Ask
from gtm.modules.advocacy.models import ClientPermissionRecord as Permission
from gtm.modules.advocacy.review_ask_schemas import ReviewAskSendIn, ReviewAskSettingsChange
from gtm.modules.content import suggested
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account, make_deal, make_user
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_outreach_sending import FakeGmail

LINK = "https://www.g2.com/products/beacon/reviews"


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


async def _customer(session, owner, name="Encore Co"):
    account = await make_account(session, name=name, assigned_to_id=owner)
    await make_deal(session, account, stage="closed_won", stage_entered_at=utc_now_naive() - timedelta(days=120))
    return account


async def _granted(session, account, status="granted", kind="reference", minutes=0):
    at = utc_now_naive() + timedelta(minutes=minutes)  # a later row is a newer decision
    session.add(Permission(id=uuid.uuid4(), account_id=account, kind=kind, status=status, granted_by_name="Jo Park", evidence_url="https://drive.example/s.pdf", created_at=at, updated_at=at))
    await session.flush()


async def _links(session):
    await review_ask.save_settings(session, ReviewAskSettingsChange(links={"g2": LINK}))


def test_the_link_carries_its_site_as_the_source_and_keeps_the_rest_of_the_address():
    account = uuid.uuid4()
    link = review_ask.tracked_link(f"{LINK}?x=1&utm_source=old", "capterra", account)
    assert "utm_source=capterra" in link and "utm_source=old" not in link and "x=1" in link and f"utm_content={str(account)[:8]}" in link
    assert review_ask.tracked_link(LINK, "gartner", account).count("utm_source=") == 1


def test_the_standard_chain_for_a_review_ask_is_the_account_owner_then_the_head():
    assert [(label, who) for label, who, *_ in suggested.TEMPLATES["review_ask"]] == [("Owner check", "account_owner"), ("Head approval", "head")]


async def test_only_a_customer_with_a_permission_on_record_outside_the_cool_down_and_with_an_owner_may_be_asked(db_session):
    owner = await make_user(db_session, role="ae", name="Olu Owner")
    ok, no_permission, withdrawn, asked_lately, unowned = [await _customer(db_session, owner if i != 4 else None, f"Co {i}") for i in range(5)]
    for account, status in ((ok, "granted"), (withdrawn, "granted"), (asked_lately, "granted"), (unowned, "granted")):
        await _granted(db_session, account, status)
    await _granted(db_session, withdrawn, "withdrawn", "reference", minutes=5)  # a newer withdrawal beats the older grant
    db_session.add(Ask(id=uuid.uuid4(), account_id=asked_lately, kind="case_study", status="done", asked_on=utc_now_naive().date() - timedelta(days=10)))
    await db_session.flush()
    found = await review_ask.eligible(db_session)
    assert [c.account.id for c in found] == [ok] and found[0].owner.name == "Olu Owner" and no_permission not in {c.account.id for c in found}


async def test_a_draft_is_a_review_ask_piece_for_the_account_owner_and_a_second_one_waits(db_session):
    owner = await make_user(db_session, role="ae")
    account = await _customer(db_session, owner)
    await _granted(db_session, account)
    await _links(db_session)
    made = await review_ask.draft(db_session, account, "g2", utc_now_naive())
    piece = await db_session.get(Piece, made.piece_id)
    assert piece.kind == "review_ask" and piece.owner_id == owner and piece.account_id == account and piece.status == "draft" and "utm_source=g2" in piece.body and made.queued_in_studio is False
    with pytest.raises(Conflict):
        await review_ask.draft(db_session, account, "g2", utc_now_naive())
    unowned = await _customer(db_session, None, "No Owner Co")
    with pytest.raises(Unprocessable):
        await review_ask.draft(db_session, unowned, "g2", utc_now_naive())


async def test_a_site_with_no_link_cannot_be_drafted_for(db_session):
    owner = await make_user(db_session, role="ae")
    account = await _customer(db_session, owner)
    await _granted(db_session, account)
    with pytest.raises(Unprocessable):
        await review_ask.draft(db_session, account, "capterra", utc_now_naive())


async def test_the_monthly_check_is_off_until_turned_on_and_only_ever_drafts(db_session, gmail):
    owner = await make_user(db_session, role="ae")
    account = await _customer(db_session, owner)
    await _granted(db_session, account)
    await _links(db_session)
    assert await review_ask.monthly(db_session, utc_now_naive()) == 0
    await review_ask.save_settings(db_session, ReviewAskSettingsChange(monthly_on=True))
    assert await review_ask.monthly(db_session, utc_now_naive()) == 1
    assert (await db_session.scalars(select(Piece).where(Piece.kind == "review_ask"))).all()[0].status == "draft" and gmail.sent == []
    assert await review_ask.monthly(db_session, utc_now_naive()) == 0  # one is already waiting


async def _approved_piece(session, rep):
    account = await _customer(session, rep.user_id)
    await _granted(session, account)
    await _links(session)
    made = await review_ask.draft(session, account, "g2", utc_now_naive())
    piece = await session.get(Piece, made.piece_id)
    piece.status, piece.approved_at = "approved", utc_now_naive()
    await session.flush()
    return account, piece


async def test_with_sending_off_nothing_is_sent_even_for_an_approved_ask(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=1)
    _, piece = await _approved_piece(db_session, rep)
    with pytest.raises(Conflict, match="aren't being sent"):
        await review_ask.send(db_session, rep, gmail, piece.id, ReviewAskSendIn(to_email="jo@client.example", contact_name="Jo"), utc_now_naive())
    assert gmail.sent == [] and (await db_session.scalars(select(Ask))).all() == []


async def test_with_sending_on_the_owner_sends_one_to_one_it_is_logged_and_the_cool_down_starts(db_session, gmail, monkeypatch):
    rep = await rep_actor(db_session, inboxes=1)
    account, piece = await _approved_piece(db_session, rep)
    await review_ask.save_settings(db_session, ReviewAskSettingsChange(send_on=True))
    monkeypatch.setattr(review_ask, "may_reach", lambda address: True)
    sent = await review_ask.send(db_session, rep, gmail, piece.id, ReviewAskSendIn(to_email="jo@client.example", contact_name="Jo"), utc_now_naive())
    assert len(gmail.sent) == 1 and gmail.sent[0]["message"]["To"] == "jo@client.example" and sent.next_ask_allowed_on is not None
    ask = (await db_session.scalars(select(Ask).where(Ask.account_id == account))).one()
    assert ask.kind == "review" and ask.status == "asked" and ask.asked_by_id == rep.user_id
    assert (await db_session.get(Piece, piece.id)).status == "posted"
    with pytest.raises(Conflict):  # the cool-down now blocks the next ask
        await review_ask.draft(db_session, account, "g2", utc_now_naive())


async def test_only_the_account_owner_sends_and_only_once_every_step_is_approved(db_session, gmail):
    rep, other = await rep_actor(db_session, inboxes=1), await rep_actor(db_session, inboxes=1)
    _, piece = await _approved_piece(db_session, rep)
    await review_ask.save_settings(db_session, ReviewAskSettingsChange(send_on=True))
    with pytest.raises(Forbidden):
        await review_ask.send(db_session, other, gmail, piece.id, ReviewAskSendIn(to_email="jo@client.example"), utc_now_naive())
    piece.status = "in_review"
    await db_session.flush()
    with pytest.raises(Conflict):
        await review_ask.send(db_session, rep, gmail, piece.id, ReviewAskSendIn(to_email="jo@client.example"), utc_now_naive())
    assert gmail.sent == []


async def test_the_audit_lists_asks_nobody_closed_agreed_ones_never_finished_and_asks_inside_the_cool_down(db_session):
    owner = await make_user(db_session, role="ae")
    stale, agreed, quick = await _customer(db_session, owner, "Stale Co"), await _customer(db_session, owner, "Agreed Co"), await _customer(db_session, owner, "Quick Co")
    today = utc_now_naive().date()
    for account, kind, status, ago in ((stale, "review", "asked", 45), (agreed, "review", "agreed", 40), (quick, "review", "done", 60), (quick, "case_study", "asked", 20)):
        db_session.add(Ask(id=uuid.uuid4(), account_id=account, kind=kind, status=status, asked_on=today - timedelta(days=ago)))
    await db_session.flush()
    report = await review_ask.audit(db_session, today)
    by_issue = {(r.issue, r.account.name) for r in report.rows}
    assert ("no_outcome", "Stale Co") in by_issue and ("agreed_not_done", "Agreed Co") in by_issue and ("cooldown_broken", "Quick Co") in by_issue
    assert report.counts["no_outcome"] == 1 and not any(r.account.name == "Quick Co" and r.issue == "no_outcome" for r in report.rows)


async def test_a_logo_or_quote_permission_alone_does_not_qualify_a_customer_for_a_review_ask(db_session):
    owner = await make_user(db_session, role="ae")
    logo_only = await _customer(db_session, owner, "Logo Co")
    await _granted(db_session, logo_only, "granted", "logo")
    assert await review_ask.may_ask(db_session, logo_only) == "No reference permission is on record for this customer."
    assert logo_only not in {c.account.id for c in await review_ask.eligible(db_session)}


async def test_a_newer_grant_after_a_withdrawal_qualifies_again_and_a_newer_withdrawal_blocks(db_session):
    owner = await make_user(db_session, role="ae")
    account = await _customer(db_session, owner)
    await _granted(db_session, account, "withdrawn", "reference", minutes=-10)
    await _granted(db_session, account, "granted", "reference", minutes=0)
    assert await review_ask.may_ask(db_session, account) is None
    await _granted(db_session, account, "withdrawn", "reference", minutes=10)
    assert "withdrawn" in (await review_ask.may_ask(db_session, account))


async def test_a_manual_draft_is_refused_without_a_review_permission_or_for_an_unknown_or_ownerless_customer(db_session):
    owner = await make_user(db_session, role="ae")
    await _links(db_session)
    bare, unowned = await _customer(db_session, owner, "Bare Co"), await _customer(db_session, None, "Unowned Co")
    await _granted(db_session, unowned)
    with pytest.raises(Conflict, match="permission"):
        await review_ask.draft(db_session, bare, "g2", utc_now_naive())
    with pytest.raises(Unprocessable):
        await review_ask.draft(db_session, unowned, "g2", utc_now_naive())
    with pytest.raises(Unprocessable):
        await review_ask.draft(db_session, uuid.uuid4(), "g2", utc_now_naive())


async def test_a_withdrawal_after_approval_stops_the_send(db_session, gmail, monkeypatch):
    rep = await rep_actor(db_session, inboxes=1)
    account = await _customer(db_session, rep.user_id)
    await _granted(db_session, account)
    await _links(db_session)
    made = await review_ask.draft(db_session, account, "g2", utc_now_naive())
    piece = await db_session.get(Piece, made.piece_id)
    piece.status, piece.approved_at = "approved", utc_now_naive()
    await review_ask.save_settings(db_session, ReviewAskSettingsChange(send_on=True))
    monkeypatch.setattr(review_ask, "may_reach", lambda address: True)
    await _granted(db_session, account, "withdrawn", "reference", minutes=5)
    with pytest.raises(Conflict, match="Not sent"):
        await review_ask.send(db_session, rep, gmail, piece.id, ReviewAskSendIn(to_email="jo@client.example", contact_name="Jo"), utc_now_naive())
    assert gmail.sent == []


async def test_a_ready_slot_alone_queues_no_studio_run_it_needs_its_own_switch_and_the_slot_has_a_builder_and_a_finisher(db_session):
    from gtm.modules.advocacy import review_ask_slot
    from gtm.modules.sourcing import runs_marketing
    from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord

    owner = await make_user(db_session, role="ae")
    account = await _customer(db_session, owner)
    await _granted(db_session, account)
    await _links(db_session)
    slot = await db_session.get(StudioJobSlotRecord, review_ask.SLOT)
    slot.enabled, slot.studio_id = True, "wf-1"
    await db_session.flush()
    assert review_ask_slot.SLOT in runs_marketing.BUILDERS and review_ask_slot.SLOT in runs_marketing.FINISH
    assert (await review_ask.draft(db_session, account, "g2", utc_now_naive())).queued_in_studio is False
    assert (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == review_ask.SLOT))).all() == []


async def test_the_studio_payload_has_no_names_or_domains_and_the_answer_only_rewrites_a_draft(db_session):
    from gtm.modules.advocacy import review_ask_slot
    from gtm.modules.sourcing.models import StudioRunRecord

    owner = await make_user(db_session, role="ae")
    account = await _customer(db_session, owner, "Secret Name Co")
    await _granted(db_session, account)
    await _links(db_session)
    made = await review_ask.draft(db_session, account, "g2", utc_now_naive())
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=review_ask.SLOT, workflow_id="wf-1", status="queued", section="sales", is_test=False, queued_at=utc_now_naive(), counts={}, skipped=[],
                          request={"run_type": "review_ask", "piece_id": str(made.piece_id), "account_id": str(account), "site": "g2", "link": made.link})
    db_session.add(run)
    await db_session.flush()
    payload = await review_ask_slot.build(db_session, run, utc_now_naive())
    assert "Secret Name" not in str(payload) and "known_domains" not in payload and str(account) not in str(payload) and made.link not in str(payload)
    await review_ask_slot.finish(db_session, run, status="succeeded", output={"body": "Hi {name}, no link here"}, error=None, now=utc_now_naive())
    assert "no link here" not in (await db_session.get(Piece, made.piece_id)).body  # a wording that loses {link} is ignored
    run.ingested_at = None
    await review_ask_slot.finish(db_session, run, status="succeeded", output={"body": "Hi {name}, a short note: {link}"}, error=None, now=utc_now_naive())
    piece = await db_session.get(Piece, made.piece_id)
    assert piece.body == "Hi {name}, a short note: {link}" and piece.status == "draft"


async def test_a_test_lead_never_gets_a_review_ask_the_send_is_refused_and_nothing_goes_out(db_session, gmail, monkeypatch):
    from tests.gtm.factories import make_prospect

    rep = await rep_actor(db_session, inboxes=1)
    account, piece = await _approved_piece(db_session, rep)
    await review_ask.save_settings(db_session, ReviewAskSettingsChange(send_on=True))
    monkeypatch.setattr(review_ask, "may_reach", lambda address: True)  # even where the environment would allow the address
    await make_prospect(db_session, account, email="stand-in@client.example", lead_origin="marketing_test")
    for address in ("stand-in@client.example", "marketing+zztest-acme@beacon.li"):  # a marked prospect, and a marked test address
        with pytest.raises(Unprocessable, match="test lead"):
            await review_ask.send(db_session, rep, gmail, piece.id, ReviewAskSendIn(to_email=address, contact_name="Jo"), utc_now_naive())
    assert gmail.sent == [] and (await db_session.scalars(select(Ask))).all() == [] and (await db_session.get(Piece, piece.id)).status == "approved"


async def test_a_zz_test_account_is_never_asked_for_a_review(db_session):
    owner = await make_user(db_session, role="ae")
    account = await _customer(db_session, owner, "ZZ TEST Encore")
    await _granted(db_session, account)
    await _links(db_session)
    assert "test account" in (await review_ask.may_ask(db_session, account))
    with pytest.raises(Conflict):
        await review_ask.draft(db_session, account, "g2", utc_now_naive())
    assert (await db_session.scalars(select(Piece).where(Piece.kind == "review_ask"))).all() == []


async def test_the_settings_show_the_standard_wording_so_an_admin_can_see_a_draft_before_any_is_made(db_session):
    view = await review_ask.settings_view(db_session)
    assert "{name}" in view.standard_wording and "{link}" in view.standard_wording and view.send_on is False and view.monthly_on is False


async def test_the_eligible_client_rule_needs_a_closed_won_deal_at_least_90_days_old_and_can_be_switched_off_or_changed(db_session):
    owner = await make_user(db_session, role="ae")
    now = utc_now_naive()
    old, fresh, open_deal, none_at_all = [await make_account(db_session, name=f"Rule Co {i}", assigned_to_id=owner) for i in range(4)]
    await make_deal(db_session, old, stage="closed_won", stage_entered_at=now - timedelta(days=91))
    await make_deal(db_session, fresh, stage="closed_won", stage_entered_at=now - timedelta(days=60))
    await make_deal(db_session, open_deal, stage="demo_done", stage_entered_at=now - timedelta(days=300))
    for account in (old, fresh, open_deal, none_at_all):
        await _granted(db_session, account)
    assert [c.account.id for c in await review_ask.eligible(db_session, now.date())] == [old]
    assert "90 days" in await review_ask.may_ask(db_session, fresh, now.date())
    assert await review_ask.may_ask(db_session, old, now.date()) is None
    changed = await review_ask.save_settings(db_session, ReviewAskSettingsChange(won_days=45))  # Rakesh can change the days
    assert (changed.won_rule_on, changed.won_days) == (True, 45)
    assert {c.account.id for c in await review_ask.eligible(db_session, now.date())} == {old, fresh}
    off = await review_ask.save_settings(db_session, ReviewAskSettingsChange(won_rule_on=False))  # or switch the rule off
    assert off.won_rule_on is False
    assert {c.account.id for c in await review_ask.eligible(db_session, now.date())} == {old, fresh, open_deal, none_at_all}
    assert await review_ask.may_ask(db_session, none_at_all, now.date()) is None
    on_again = await review_ask.save_settings(db_session, ReviewAskSettingsChange(won_rule_on=True, won_days=90))
    assert (on_again.won_rule_on, on_again.won_days) == (True, 90)
