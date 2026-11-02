"""Someone on a live deal hears from the rep's own mailbox, never an outreach inbox; what a card says is what happens; and how the words read is checked at every step."""
from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from sqlalchemy import text

from gtm.integrations.google_workspace import GoogleError
from gtm.modules.deals import stages
from gtm.modules.outreach import actions, own_mailbox, page, sender
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.schemas import DraftEdit
from gtm.modules.sequences import enroll
from gtm.modules.sequences.schemas import EnrollIn, EnrollOverride
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row, link_stakeholder, make_account, make_deal, make_prospect
from tests.gtm.test_gtm_outreach import company_for, make_inbox, person, rep_actor, sequence_with, written
from tests.gtm.test_gtm_outreach_sending import FakeGmail, approved, fresh, moment, new_step, reply_step, scene, sessions_of

_d = OutreachDraftRecord
PRODUCTION_ORDER = ["reprospect", "nurture", "new_stage_18", "demo_scheduled", "demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review", "closed_won", "backlog", "churned", "not_a_fit", "cold", "closed_lost", "on_hold"]
LIVE = {"demo_scheduled", "demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review", "closed_won"}
ONE_BLOCK = (
    "For a Head of Professional Services, scaling implementation delivery while keeping manual configuration and follow-up manageable is a familiar challenge. "
    "Beacon helps automate repeatable implementation tasks, so consultants can spend more time on customer-specific work and less on routine setup. "
    "Would you be open to a short conversation about where repeatable work is adding the most effort to your delivery process?"
)


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "@acme.example")
    monkeypatch.setattr(get_settings(), "gmail_client_id", "client")


@pytest.fixture(autouse=True)
async def workspace_in_utc(db_session):
    await db_session.execute(text("UPDATE workspace_settings SET analytics_settings = jsonb_set(COALESCE(analytics_settings, '{}')::jsonb, '{workspace_timezone}', '\"UTC\"')"))


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


class Tokens:
    def __init__(self, session) -> None:
        pass

    async def access_token(self, user_id: uuid.UUID) -> str:
        return "own-token"


class NoTokens(Tokens):
    async def access_token(self, user_id: uuid.UUID) -> str:
        raise GoogleError("Google needs their account connected again.")


async def own_gmail(session, rep, address: str = "ada@beacon.li", connected_at: datetime | None = None, *, active: bool = True) -> None:
    await insert_row(session, "user_email_connections", user_id=rep.user_id, email_address=address, token_data='{"token": "t"}', is_active=active, backfill_completed=False, backfill_days=90, connected_at=connected_at or datetime(2026, 1, 1), updated_at=datetime(2026, 1, 1), is_admin_folder=False)


async def on_a_deal(session, contact: uuid.UUID, stage: str = "demo_scheduled") -> uuid.UUID:
    company = await session.scalar(text("SELECT company_id FROM contacts WHERE id = :id"), {"id": contact})
    return await make_deal(session, company, name=f"Deal {uuid.uuid4().hex[:5]}", stage=stage)


async def tick(session, gmail: FakeGmail, when: datetime, tokens=Tokens):
    return await sender.run_sends(sessions_of(session), gmail, when, tokens=tokens)


def pipeline(ids: list[str], closed: set[str] = frozenset()) -> stages.PipelineSettings:
    return stages.PipelineSettings([stages.Stage(stage, stage, "closed" if stage in closed else "active", "#000000") for stage in ids], {"active": ["demo_scheduled", "demo_done"]}, [])


def test_live_stages_come_from_the_workspaces_own_order():
    closed = {"nurture", "closed_won", "backlog", "churned", "not_a_fit", "cold", "closed_lost", "on_hold"}
    assert own_mailbox.live_stage_ids(pipeline(PRODUCTION_ORDER, closed)) == LIVE


def test_a_stage_added_inside_the_stretch_counts_and_one_before_it_doesnt():
    ids = ["mql", "reprospect", "demo_scheduled", "new_review", "demo_done", "closed_won", "cold"]
    assert own_mailbox.live_stage_ids(pipeline(ids, {"closed_won", "cold"})) == {"demo_scheduled", "new_review", "demo_done", "closed_won"}


def test_with_the_stages_renamed_it_falls_back_on_the_funnel():
    assert own_mailbox.live_stage_ids(pipeline(["a", "demo_scheduled", "demo_done"])) == {"demo_scheduled", "demo_done", "closed_won"}


async def test_who_counts_as_on_a_live_deal(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    account = await make_account(db_session, name="Live", domain="live.example")
    at_account = await person(db_session, rep, account, "Ana")
    await make_deal(db_session, account, name="Live deal", stage="poc_wip")
    won = await make_account(db_session, name="Won", domain="won.example")
    at_won = await person(db_session, rep, won, "Wes")
    await make_deal(db_session, won, name="Won deal", stage="closed_won")
    elsewhere = await make_account(db_session, name="Elsewhere", domain="else.example")
    stakeholder = await person(db_session, rep, elsewhere, "Sam")
    await link_stakeholder(db_session, await make_deal(db_session, await make_account(db_session, name="Other", domain="other.example"), name="Other deal", stage="demo_done"), stakeholder)
    rows = {}
    for stage in ("closed_lost", "not_a_fit", "cold", "nurture", "on_hold", "backlog", "reprospect", "new_stage_18", "churned"):
        company = await make_account(db_session, name=stage, domain=f"{stage.replace('_', '')}.example")
        rows[stage] = await person(db_session, rep, company, "Lou")
        await make_deal(db_session, company, name=f"{stage} deal", stage=stage)
    gone = await make_account(db_session, name="Gone", domain="gone.example")
    deleted = await person(db_session, rep, gone, "Del")
    await make_deal(db_session, gone, name="Deleted deal", stage="demo_done", deleted_at=utc_now_naive())
    found = await own_mailbox.on_live_deals(db_session, [at_account, at_won, stakeholder, deleted, *rows.values()])
    assert found == {at_account, at_won, stakeholder}


async def test_main_mailbox_is_the_first_connected_and_an_alternate_never_sends(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    await own_gmail(db_session, rep, "ada@beaconli.com", datetime(2026, 6, 1))
    await own_gmail(db_session, rep, "ada@beacon.li", datetime(2026, 1, 1))
    assert (await own_mailbox.main_addresses(db_session, [rep.user_id]))[rep.user_id] == "ada@beacon.li"


async def test_someone_on_a_live_deal_gets_it_from_the_reps_own_mailbox(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    await own_gmail(db_session, rep)
    await on_a_deal(db_session, contact)
    draft = await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert draft.status == "sent" and draft.outreach_inbox_id is None and draft.send_via == own_mailbox.OWN
    message = gmail.sent[0]["message"]
    assert "ada@beacon.li" in message["From"] and "trybeacon.co" not in message["From"]


async def test_someone_added_past_a_live_deal_still_hears_from_the_reps_own_mailbox(db_session, gmail):
    rep = await rep_actor(db_session)
    await own_gmail(db_session, rep)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    await make_deal(db_session, company, name="Acme - Beacon", stage="poc_wip", assigned_to_id=rep.user_id)
    sequence = await sequence_with(db_session, rep, [new_step()])
    held = await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[contact]))
    assert held.enrolled + held.queued == 0
    allowed = await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[contact], overrides=[EnrollOverride(prospect_id=contact, reason="Spoke to them, they asked for this.")]))
    assert allowed.enrolled + allowed.queued == 1
    draft = await approved(db_session, rep, contact, moment())
    await sender.run_sends(sessions_of(db_session), gmail, moment(), tokens=Tokens)
    await fresh(db_session, draft)
    assert draft.status == "sent" and draft.send_via == own_mailbox.OWN and draft.outreach_inbox_id is None
    assert "ada@beacon.li" in gmail.sent[0]["message"]["From"]


async def test_with_no_gmail_it_waits_and_says_so_and_never_falls_back(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    await on_a_deal(db_session, contact, "closed_won")
    draft = await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert gmail.sent == [] and draft.status == "approved" and draft.outreach_inbox_id is None and draft.send_note == own_mailbox.NO_OWN_GMAIL


async def test_nothing_goes_when_the_gmail_cant_be_used(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    await own_gmail(db_session, rep)
    await on_a_deal(db_session, contact)
    draft = await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment(), tokens=NoTokens)
    await fresh(db_session, draft)
    assert gmail.sent == [] and draft.status == "approved" and draft.outreach_inbox_id is None and draft.send_note == own_mailbox.NO_OWN_GMAIL


async def test_a_lost_deal_doesnt_change_where_it_goes_from(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    await own_gmail(db_session, rep)
    await on_a_deal(db_session, contact, "closed_lost")
    draft = await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert draft.status == "sent" and draft.outreach_inbox_id is not None and "trybeacon.co" in gmail.sent[0]["message"]["From"]


async def test_placed_on_an_inbox_then_the_deal_goes_live_it_moves_to_their_own(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    await own_gmail(db_session, rep)
    draft = await approved(db_session, rep, contact, moment())
    await sender.plan(db_session, moment(hour=3))
    await db_session.flush()
    await fresh(db_session, draft)
    assert draft.status == "scheduled" and draft.outreach_inbox_id is not None
    await on_a_deal(db_session, contact)
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert draft.status == "sent" and draft.outreach_inbox_id is None and "ada@beacon.li" in gmail.sent[0]["message"]["From"]


async def test_an_outreach_inbox_wont_take_it_at_the_last_moment_either(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    await own_gmail(db_session, rep)
    draft = await approved(db_session, rep, contact, moment())
    await sender.plan(db_session, moment())
    await db_session.flush()
    await on_a_deal(db_session, contact)
    assert await sender.claim(db_session, moment()) == []
    await fresh(db_session, draft)
    assert draft.status == "approved" and draft.outreach_inbox_id is None


async def test_a_reply_goes_from_their_own_mailbox_too_in_the_same_conversation(db_session, gmail):
    rep, contact, enrollment = await scene(db_session)
    await own_gmail(db_session, rep)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    await on_a_deal(db_session, contact)
    now = moment()
    answer = _d(id=uuid.uuid4(), enrollment_id=enrollment.id, contact_id=contact, channel="reply_email", thread="reply", body="Tuesday works for us.", generated_body="Tuesday works for us.", generated_at=now, status="draft", inputs={"answers": {"rfc": "<r1@x>", "thread_id": "their-thread", "subject": "Pricing", "inbox_id": str(inbox.id)}}, created_at=now, updated_at=now)
    db_session.add(answer)
    await db_session.flush()
    await actions.approve(db_session, rep, answer.id, now)
    await tick(db_session, gmail, now)
    await fresh(db_session, answer)
    message = gmail.sent[0]["message"]
    assert answer.status == "sent" and "ada@beacon.li" in message["From"] and message["In-Reply-To"] == "<r1@x>" and message["Subject"] == "Re: Pricing"
    assert gmail.sent[0]["thread_id"] is None  # that thread belongs to the outreach inbox


async def test_a_follow_up_to_an_email_an_inbox_sent_stays_in_the_conversation(db_session, gmail):
    rep, contact, enrollment = await scene(db_session, [new_step(), reply_step()])
    await own_gmail(db_session, rep)
    first = await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    await fresh(db_session, first)
    assert first.outreach_inbox_id is not None
    await on_a_deal(db_session, contact)
    later = moment(days=2)
    follow = await approved(db_session, rep, contact, later, body="Following up, Dana.", subject=None)
    await tick(db_session, gmail, later)
    await fresh(db_session, follow)
    assert follow.status == "sent" and "ada@beacon.li" in gmail.sent[1]["message"]["From"] and gmail.sent[1]["message"]["In-Reply-To"] == first.rfc_message_id and gmail.sent[1]["thread_id"] is None


async def test_opening_gmail_by_hand_for_someone_on_a_live_deal_uses_their_own_mailbox(db_session):
    rep, contact, _ = await scene(db_session)
    await on_a_deal(db_session, contact)
    draft = await approved(db_session, rep, contact, moment())
    done = await actions.send_manually(db_session, rep, draft.id, moment())
    await fresh(db_session, draft)
    assert done.inbox_email is None and "/mail/u/0/" in done.url and draft.outreach_inbox_id is None


# What the card says


async def card_of(session, draft) -> object:
    await session.flush()
    return await page.card_of(session, draft.id)


async def test_the_label_says_their_own_email_on_a_live_deal_and_it_goes_from_there(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    await own_gmail(db_session, rep)
    await on_a_deal(db_session, contact)
    draft = await written(db_session, contact, "Hello Dana")
    card = await card_of(db_session, draft)
    assert (card.sending_from.kind, card.sending_from.email) == ("own", "ada@beacon.li")
    await actions.approve(db_session, rep, draft.id, moment())
    await tick(db_session, gmail, moment())
    assert card.sending_from.email in gmail.sent[0]["message"]["From"]


async def test_the_label_names_the_inbox_for_someone_not_on_a_deal(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    _, contact, _ = await scene(db_session, rep=rep)
    draft = await written(db_session, contact, "Hello Dana")
    card = await card_of(db_session, draft)
    assert (card.sending_from.kind, card.sending_from.email) == ("outreach", inbox.email)
    await actions.approve(db_session, rep, draft.id, moment())
    await tick(db_session, gmail, moment())
    assert inbox.email in gmail.sent[0]["message"]["From"]


async def test_the_label_says_when_nothing_can_send_it(db_session):
    _, contact, _ = await scene(db_session)
    await on_a_deal(db_session, contact)
    card = await card_of(db_session, await written(db_session, contact, "Hello Dana"))
    assert card.sending_from.email is None and card.sending_from.kind == "own" and card.sending_from.note == own_mailbox.NO_OWN_GMAIL


async def test_a_linkedin_step_has_no_label(db_session):
    from tests.gtm.test_gtm_outreach import connect_step

    rep, contact, _ = await scene(db_session, [connect_step()])
    assert (await card_of(db_session, await written(db_session, contact, "Hello Dana", None))).sending_from is None


# How it reads


async def test_a_stored_one_block_draft_reads_right_on_the_card_with_nothing_written(db_session):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, ONE_BLOCK)
    card = await card_of(db_session, draft)
    assert card.body.startswith("Hi Dana,\n\nFor a Head") and card.body.endswith("Best,\nAda") and "\n\nWould you be open" in card.body
    assert card.message_check.stops == [] and card.message_check.fixed_text is None and card.message_check.fixes
    assert any("job title" in flag for flag in card.message_check.flags)
    await fresh(db_session, draft)
    assert draft.body == ONE_BLOCK


async def test_approve_saves_what_the_card_showed(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, ONE_BLOCK)
    shown = (await card_of(db_session, draft)).body
    await actions.approve(db_session, rep, draft.id, moment())
    await fresh(db_session, draft)
    assert draft.body == shown and draft.generated_body == shown and draft.edited is False
    await tick(db_session, gmail, moment())
    assert gmail.sent[0]["text"].replace("\r\n", "\n").startswith(shown)


async def test_saving_what_the_card_showed_isnt_a_rep_editing_it(db_session):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, ONE_BLOCK)
    shown = (await card_of(db_session, draft)).body
    await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Hi", body=shown), moment())
    await fresh(db_session, draft)
    assert draft.edited is False


async def test_a_reps_own_block_isnt_changed_and_stops_until_they_take_the_fix(db_session):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana")
    card = await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Hi", body=ONE_BLOCK), moment())
    assert card.body == ONE_BLOCK and "long block" in card.message_check.stops[0] and card.message_check.fixed_text.startswith("Hi Dana,")
    with pytest.raises(Unprocessable, match="long block"):
        await actions.approve(db_session, rep, draft.id, moment())
    await fresh(db_session, draft)
    assert draft.body == ONE_BLOCK and draft.status == "draft"
    await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Hi", body=card.message_check.fixed_text), moment())
    await actions.approve(db_session, rep, draft.id, moment())
    await fresh(db_session, draft)
    assert draft.status == "approved"


async def test_a_placeholder_stops_a_draft_at_approve(db_session):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hi Dana,\n\nSee you on {{meeting_date}}.\n\nBest,\nAda")
    assert "placeholder" in (await card_of(db_session, draft)).message_check.stops[0]
    with pytest.raises(Unprocessable, match="placeholder"):
        await actions.approve(db_session, rep, draft.id, moment())


async def test_what_was_approved_before_this_is_checked_at_send(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, ONE_BLOCK)
    draft.status, draft.approved_by, draft.approved_at = "approved", rep.user_id, moment()
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert draft.status == "sent" and gmail.sent[0]["text"].replace("\r\n", "\n").startswith("Hi Dana,\n\nFor a Head")


async def test_a_reps_block_approved_before_this_comes_back_to_them_at_send(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, ONE_BLOCK)
    draft.status, draft.approved_by, draft.approved_at, draft.edited = "approved", rep.user_id, moment(), True
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert gmail.sent == [] and draft.status == "draft" and "long block" in draft.error


async def test_the_inboxs_own_signature_means_no_sign_off_is_added(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    inbox.signature = "Ada Rep\nBeacon"
    _, contact, _ = await scene(db_session, rep=rep)
    assert not (await card_of(db_session, await written(db_session, contact, "Hi Dana,\n\nGood to meet you."))).body.endswith("Best,\nAda")


async def test_the_check_endpoint_spends_nothing_and_says_what_it_found(db_session, api):
    from tests.gtm.factories import bearer, make_user, token_for

    rep = await make_user(db_session, role="ae", name="Priya Nair")
    company = await make_account(db_session, name="Initech", domain="initech.example")
    ana = await make_prospect(db_session, company, first_name="Ana", email="ana@initech.example")
    await db_session.commit()
    found = await api.post("/api/v2/outreach/message-check", json={"body": ONE_BLOCK, "channel": "email", "prospect_id": str(ana)}, headers=bearer(token_for(rep, "ae")))
    assert found.status_code == 200
    assert "long block" in found.json()["stops"][0] and found.json()["fixed_text"].startswith("Hi Ana,") and found.json()["fixed_text"].endswith("Best,\nPriya")
    assert (await api.post("/api/v2/outreach/message-check", json={"body": "Hi Ana,\n\nGood to meet you.\n\nBest,\nPriya", "prospect_id": str(ana)}, headers=bearer(token_for(rep, "ae")))).json() == {"stops": [], "flags": [], "fixes": [], "fixed_text": None, "tone_read": False}


async def test_view_as_cant_post_to_it(db_session, api):
    from tests.gtm.factories import bearer, make_user, token_for

    rep = await make_user(db_session, role="ae")
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    assert (await api.post("/api/v2/outreach/message-check", json={"body": "Hello"}, headers=bearer(token_for(rep, "ae", impersonated_by=admin)))).status_code == 403
