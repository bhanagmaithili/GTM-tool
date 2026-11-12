"""Campaign email through outreach inboxes (spec section 22): connecting, the limits, threads, what comes back, and an inbox pausing itself."""
from __future__ import annotations

import base64
import email
import email.policy
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text

from gtm.integrations.gmail import GmailError, HistoryTooOld, MailMessage, Tokens, text_of_signature
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord
from gtm.modules.outreach import actions, capacity, inbox_health, inbox_limits, inbox_sync, inboxes, page, placing, sender
from gtm.modules.outreach.inboxes_api import gmail_dependency
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.schemas import InboxChange
from gtm.modules.outreach.vocabulary import BOUNCE_HOLD, ELSEWHERE_HOLD, SEND_GAP_MINUTES
from gtm.modules.prospect_runs import queueing
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.manage import _store
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.modules.sequences.schemas import StepIn
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.outbound import BLOCKED_NOTE, may_reach
from gtm.platform.secrets import unseal
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_outreach import admin_actor, company_for, draft_of, enrolled, make_inbox, person, rep_actor, sequence_with, written

_d = OutreachDraftRecord
_i = OutreachInboxRecord


def moment(hour: int = 14, days: int = 0) -> datetime:
    """A Tuesday ahead of the real clock, inside the send window in UTC. Two days on, so a step a day after the real now is due before it starts."""
    day = datetime.utcnow().date() + timedelta(days=2)
    while day.weekday() != 1:
        day += timedelta(days=1)
    return datetime.combine(day + timedelta(days=days), time(hour))


class FakeGmail:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.mail: dict[str, MailMessage] = {}
        self.new: list[str] = []
        self.fail_send: Exception | None = None
        self.address = "ada@trybeacon.co"
        self.refresh_token: str | None = "refresh-1"
        self.refreshes = 0
        self.too_old = False

    def connect_url(self, state: str) -> str:
        return f"https://google.test/auth?state={state}"

    async def sent_to(self, access_token: str, address: str, subject: str) -> bool:
        return any(item["message"]["To"] == address and subject in (item["message"]["Subject"] or "") for item in self.sent)

    async def exchange_code(self, code: str, now: datetime) -> Tokens:
        return Tokens(f"access-{code}", now + timedelta(hours=1), self.refresh_token, ["gmail.send"])

    async def refresh(self, refresh_token: str, now: datetime) -> Tokens:
        self.refreshes += 1
        return Tokens("access-new", now + timedelta(hours=1))

    async def profile(self, access_token: str) -> dict[str, Any]:
        return {"emailAddress": self.address, "historyId": "100"}

    async def signature(self, access_token: str, address: str) -> str | None:
        return "Ada Rep\nBeacon"

    async def send(self, access_token: str, raw: str, thread_id: str | None) -> dict[str, Any]:
        if self.fail_send:
            raise self.fail_send
        message = email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), policy=email.policy.default)
        number = len(self.sent) + 1
        self.sent.append({"message": message, "thread_id": thread_id, "text": message.get_body(preferencelist=("plain",)).get_content()})
        return {"id": f"g{number}", "threadId": thread_id or f"t{number}"}

    async def rfc_message_id(self, access_token: str, gmail_id: str) -> str | None:
        return f"<{gmail_id}@mail.test>"

    async def added_since(self, access_token: str, history_id: str) -> tuple[list[str], str | None]:
        if self.too_old:
            raise HistoryTooOld("gone", status=404)
        ids, self.new = self.new, []
        return ids, "200"

    async def recent_ids(self, access_token: str) -> list[str]:
        return list(self.mail)

    async def message(self, access_token: str, gmail_id: str) -> MailMessage | None:
        return self.mail.get(gmail_id)

    def arrives(self, gmail_id: str, *, labels: tuple[str, ...] = ("INBOX",), thread_id: str | None = None, text_body: str = "", **headers: str) -> None:
        self.mail[gmail_id] = MailMessage(id=gmail_id, thread_id=thread_id, labels=list(labels), headers={key.rstrip("_").replace("_", "-").lower(): value for key, value in headers.items()}, text=text_body)
        self.new.append(gmail_id)


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    """Outside production, only what's listed can be emailed. These tests' contacts are at this domain."""
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "@acme.example")
    monkeypatch.setattr(get_settings(), "gmail_client_id", "client")


@pytest.fixture(autouse=True)
async def workspace_in_utc(db_session):
    """Days and windows here are in UTC, whatever the database this runs on is set to."""
    await db_session.execute(text("UPDATE workspace_settings SET analytics_settings = jsonb_set(COALESCE(analytics_settings, '{}')::jsonb, '{workspace_timezone}', '\"UTC\"')"))


def sessions_of(session):
    @asynccontextmanager
    async def factory():
        yield session

    return factory


async def tick(session, gmail: FakeGmail, when: datetime) -> dict[str, int]:
    return await sender.run_sends(sessions_of(session), gmail, when)


async def read_mail(session, gmail: FakeGmail, when: datetime) -> dict[str, int]:
    return await inbox_sync.run_sync(sessions_of(session), gmail, when)


def reply_step(wait: int = 1) -> StepIn:
    return StepIn(kind="email", wait_amount=wait, goal="Follow up", thread_reply=True)


def new_step(wait: int = 0) -> StepIn:
    return StepIn(kind="email", wait_amount=wait, goal="Say hello", thread_reply=False)


async def scene(session, steps: list[StepIn] | None = None, *, first: str = "Dana", rep=None, **fields: Any):
    rep = rep or await rep_actor(session)
    company = await company_for(session, rep, name=f"Acme{uuid.uuid4().hex[:4]}")
    contact = await person(session, rep, company, first, **{"timezone": "UTC", **fields})
    sequence = await sequence_with(session, rep, steps or [new_step()])
    enrollment = await enrolled(session, rep, sequence, contact)
    return rep, contact, enrollment


async def approved(session, rep, contact, when: datetime, *, body: str = "Hello Dana", subject: str | None = "Quick question") -> _d:
    draft = await written(session, contact, body, subject)
    await actions.approve(session, rep, draft.id, when)
    return draft


async def inboxes_of(session, rep) -> list[_i]:
    return list((await session.scalars(select(_i).where(_i.user_id == rep.user_id).order_by(_i.email).execution_options(populate_existing=True))).all())


async def fresh(session, draft: _d) -> _d:
    await session.refresh(draft)
    return draft


# Connecting


async def test_connecting_keeps_the_token_sealed_and_a_link_works_once(db_session, gmail, monkeypatch):
    monkeypatch.setattr(get_settings(), "token_encryption_key", "OPgmKyVYKBKMOaG_Y4cDPnr4O7XwNPVqTAvlqLgEefM=")
    rep = await rep_actor(db_session, inboxes=0)
    await _store(db_session, rep, {"outreach": {**outreach_settings(await engine.settings(db_session)), "domains": ["trybeacon.co"]}})
    url, _ = await inboxes.start_connect(db_session, rep, gmail, moment())
    state = url.rpartition("=")[2]
    target = await inboxes.finish_connect(db_session, gmail, "code", state, None, None, moment())
    assert target.endswith("/settings/inboxes?outreach_inbox=connected&email=ada%40trybeacon.co")
    inbox, = await inboxes_of(db_session, rep)
    assert inbox.status == "active" and inbox.domain == "trybeacon.co" and inbox.signature == "Ada Rep\nBeacon" and inbox.history_id == "100"
    assert inbox.oauth_refresh_token != "refresh-1" and inbox.oauth_refresh_token.startswith("fernet:") and unseal(inbox.oauth_refresh_token) == "refresh-1"
    assert "outreach_inbox=expired" in await inboxes.finish_connect(db_session, gmail, "code", state, None, None, moment())
    view = (await inboxes.overview(db_session, rep, moment())).inboxes[0]
    assert "refresh-1" not in view.model_dump_json() and "fernet:" not in view.model_dump_json()


async def test_an_inbox_on_an_already_warmed_domain_sends_from_today_and_still_ramps(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    outreach = outreach_settings(await engine.settings(db_session))
    assert outreach["warmed_domains"] == ["beaconli.com", "beaconli.co"]  # The default (spec 49.8).
    await _store(db_session, rep, {"outreach": {**outreach, "domains": ["beaconli.com"]}})
    gmail.address = "ada@beaconli.com"
    url, _ = await inboxes.start_connect(db_session, rep, gmail, moment())
    assert "outreach_inbox=connected" in await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], None, None, moment())
    inbox, = await inboxes_of(db_session, rep)
    assert inbox.status == "active" and inbox.warmup_waived_at == moment() and inbox_limits.ready_from(inbox) == moment()
    assert inbox_limits.cap_today(inbox, outreach, moment()) == outreach["ramp_week_1"]  # The normal ramp, from today.


async def test_every_outreach_domain_counts_as_warmed_and_one_already_connected_is_left_alone(db_session, gmail):
    """Rakesh, 4 Nov: "assume all the outreach domains are already warmed". A settings row that never saved a warmed list counts too."""
    rep = await rep_actor(db_session, inboxes=0)
    outreach = {key: value for key, value in outreach_settings(await engine.settings(db_session)).items() if key != "warmed_domains"}
    await _store(db_session, rep, {"outreach": {**outreach, "domains": ["trybeacon.co", "beaconli.com"]}})
    url, _ = await inboxes.start_connect(db_session, rep, gmail, moment())
    await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], None, None, moment())
    inbox, = await inboxes_of(db_session, rep)
    assert inbox.status == "active" and inbox.warmup_waived_at == moment()  # trybeacon.co was never on the old warmed list
    assert inbox_limits.cap_today(inbox, outreach_settings(await engine.settings(db_session)), moment()) == outreach["ramp_week_1"]  # still ramps
    other = await rep_actor(db_session, inboxes=0)
    await make_inbox(db_session, other, "bo@beaconli.com")
    gmail.address = "bo@beaconli.com"
    url, _ = await inboxes.start_connect(db_session, other, gmail, moment())
    await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], None, None, moment())
    kept, = await inboxes_of(db_session, other)
    assert kept.warmup_waived_at is None  # Connected before the setting: it keeps its own warm-up.


@pytest.mark.parametrize(("address", "problem"), [("ada@beacon.li", "protected"), ("ada@gmail.com", "domain")])
async def test_only_an_outreach_domain_can_connect(db_session, gmail, address, problem):
    rep = await rep_actor(db_session, inboxes=0)
    await _store(db_session, rep, {"outreach": {**outreach_settings(await engine.settings(db_session)), "domains": ["trybeacon.co"]}})
    gmail.address = address
    url, _ = await inboxes.start_connect(db_session, rep, gmail, moment())
    assert f"outreach_inbox={problem}" in await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], None, None, moment())
    assert await inboxes_of(db_session, rep) == []


async def test_connecting_says_when_it_cant(db_session, gmail, monkeypatch):
    rep = await rep_actor(db_session, inboxes=0)
    with pytest.raises(Conflict, match="outreach domains"):
        await inboxes.start_connect(db_session, rep, gmail, moment())
    await _store(db_session, rep, {"outreach": {**outreach_settings(await engine.settings(db_session)), "domains": ["trybeacon.co"]}})
    monkeypatch.setattr(get_settings(), "environment", "production")
    monkeypatch.setattr(get_settings(), "token_encryption_key", "")
    with pytest.raises(Conflict, match="TOKEN_ENCRYPTION_KEY"):
        await inboxes.start_connect(db_session, rep, gmail, moment())
    monkeypatch.setattr(get_settings(), "environment", "development")
    await make_inbox(db_session, rep, "one@trybeacon.co")
    url, _ = await inboxes.start_connect(db_session, rep, gmail, moment())
    await make_inbox(db_session, rep, "two@trybeacon.co")
    # No limit on how many (Rakesh, 12 Nov: the listed domains are the guard): a third on a listed domain connects.
    gmail.address = "three@trybeacon.co"
    assert "outreach_inbox=connected" in await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], None, None, moment())
    assert len(await inboxes_of(db_session, rep)) == 3
    # One on a domain that isn't listed is still refused.
    other, _ = await inboxes.start_connect(db_session, rep, gmail, moment())
    gmail.address = "four@elsewhere.example"
    assert "outreach_inbox=domain" in await inboxes.finish_connect(db_session, gmail, "code", other.rpartition("=")[2], None, None, moment())
    assert len(await inboxes_of(db_session, rep)) == 3


async def test_a_consent_link_is_tied_to_the_browser_where_it_can_be(db_session, gmail, monkeypatch):
    monkeypatch.setattr(get_settings(), "frontend_url", "https://crm.example")
    monkeypatch.setattr(get_settings(), "outreach_oauth_redirect_uri", "https://crm.example/api/v2/outreach/inboxes/callback")
    rep = await rep_actor(db_session, inboxes=0)
    await _store(db_session, rep, {"outreach": {**outreach_settings(await engine.settings(db_session)), "domains": ["trybeacon.co"]}})
    url, nonce = await inboxes.start_connect(db_session, rep, gmail, moment())
    assert nonce and "outreach_inbox=expired" in await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], "somebody-else", None, moment())
    url, nonce = await inboxes.start_connect(db_session, rep, gmail, moment())
    assert "outreach_inbox=connected" in await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], nonce, None, moment())


async def test_someone_elses_inbox_stays_theirs_and_a_refused_grant_says_so(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    other = await rep_actor(db_session, inboxes=0)
    await _store(db_session, rep, {"outreach": {**outreach_settings(await engine.settings(db_session)), "domains": ["trybeacon.co"]}})
    await make_inbox(db_session, other, "ada@trybeacon.co")
    url, _ = await inboxes.start_connect(db_session, rep, gmail, moment())
    assert "outreach_inbox=taken" in await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], None, None, moment())
    url, _ = await inboxes.start_connect(db_session, rep, gmail, moment())
    assert "outreach_inbox=denied" in await inboxes.finish_connect(db_session, gmail, None, url.rpartition("=")[2], None, "access_denied", moment())


async def test_the_callback_needs_no_sign_in_and_the_api_is_only_yours(api, db_session, gtm_app, gmail):
    gtm_app.dependency_overrides[gmail_dependency] = lambda: gmail
    answer = await api.get("/api/v2/outreach/inboxes/callback", params={"code": "c", "state": "made-up"}, follow_redirects=False)
    assert answer.status_code == 302 and "outreach_inbox=expired" in answer.headers["location"]
    rep_id = await make_user(db_session, role="sdr")
    other_id = await make_user(db_session, role="sdr")
    other = rep_actor_like(other_id)
    mine = await make_inbox(db_session, rep_actor_like(rep_id), "ada@trybeacon.co")
    await make_inbox(db_session, other, "bo@trybeacon.co")
    listed = (await api.get("/api/v2/outreach/inboxes", headers=bearer(token_for(rep_id, "sdr")))).json()
    assert [row["email"] for row in listed["inboxes"]] == ["ada@trybeacon.co"] and listed["is_admin"] is False
    assert (await api.post(f"/api/v2/outreach/inboxes/{mine.id}/resume", headers=bearer(token_for(rep_id, "sdr")))).status_code == 403
    theirs = await db_session.scalar(select(_i).where(_i.email == "bo@trybeacon.co"))
    assert (await api.post(f"/api/v2/outreach/inboxes/{theirs.id}/disconnect", headers=bearer(token_for(rep_id, "sdr")))).status_code == 404


def rep_actor_like(user_id: uuid.UUID):
    from gtm.platform.auth import Actor

    return Actor(user_id=user_id, email="x@beacon.li", name="X", role="sdr")


# The limits


async def test_the_warm_up_gate_and_the_ramp(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    conf = outreach_settings({})
    start = moment()
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co", status="warming", started=start, created=start)
    assert inbox_limits.cap_today(inbox, conf, start + timedelta(days=20)) == 0
    inbox.status = "active"
    assert inbox_limits.cap_today(inbox, conf, start + timedelta(days=20)) == 0  # Even marked active, the date holds.
    assert inbox_limits.cap_today(inbox, conf, start + timedelta(days=21)) == 15
    assert inbox_limits.cap_today(inbox, conf, start + timedelta(days=27)) == 15
    assert inbox_limits.cap_today(inbox, conf, start + timedelta(days=28)) == 25
    assert inbox_limits.cap_today(inbox, conf, start + timedelta(days=35)) == 30
    inbox.daily_cap = 20
    assert inbox_limits.cap_today(inbox, conf, start + timedelta(days=28)) == 20 and inbox_limits.cap_today(inbox, conf, start + timedelta(days=60)) == 20


async def test_the_ramp_counts_from_the_warm_up_date_not_from_when_it_was_connected(db_session):
    """Rakesh, 12 Nov: a warm-up date set to when it was really warmed. An old date is the full cap, a recent one ramps 15 then 25."""
    rep = await rep_actor(db_session, inboxes=0)
    conf = outreach_settings({})
    today = moment()
    ago = lambda days: today - timedelta(days=days)  # noqa: E731
    cap = lambda inbox: inbox_limits.cap_today(inbox, conf, today)  # noqa: E731
    connected_today = dict(created=today)
    old = await make_inbox(db_session, rep, "old@trybeacon.co", started=ago(41), **connected_today)  # warm-up ended 20 days ago
    assert cap(old) == conf["inbox_cap"]
    just_over = await make_inbox(db_session, rep, "k@trybeacon.co", started=ago(22), **connected_today)  # ended yesterday: week 1
    assert cap(just_over) == conf["ramp_week_1"]
    week_2 = await make_inbox(db_session, rep, "w2@trybeacon.co", started=ago(30), **connected_today)  # ended 9 days ago
    assert cap(week_2) == conf["ramp_week_2"]
    recent = await make_inbox(db_session, rep, "new@trybeacon.co", started=ago(8), **connected_today)  # still warming
    assert cap(recent) == 0
    old.daily_cap = 45
    assert cap(old) == 45  # its own cap
    # A waiver counts as the end of its warm-up: it ramps from the waiver, unless the date says it ended earlier.
    waived = await make_inbox(db_session, rep, "wv@trybeacon.co", started=today, **connected_today)
    waived.warmup_waived_at = today
    assert cap(waived) == conf["ramp_week_1"]
    waived.warmup_started_at = ago(60)
    assert cap(waived) == conf["inbox_cap"]  # the admin then set the date it was really warmed
    waived.status = "paused"
    assert cap(waived) == 0


async def test_a_warming_inbox_never_sends_until_an_admin_says(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    admin = await admin_actor(db_session)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    _, contact, _ = await scene(db_session, rep=rep)
    draft = await approved(db_session, rep, contact, moment())
    inbox.status, inbox.warmup_started_at, inbox.created_at = "warming", moment(), moment()
    assert (await tick(db_session, gmail, moment()))["sent"] == 0 and gmail.sent == []
    assert (await fresh(db_session, draft)).status == "approved" and "No outreach inbox" in draft.send_note
    with pytest.raises(Forbidden):
        await inboxes.waive_warmup(db_session, rep, inbox.id, moment())
    await inboxes.waive_warmup(db_session, admin, inbox.id, moment())
    assert (await tick(db_session, gmail, moment() + timedelta(minutes=1)))["sent"] == 1


async def test_a_warmed_up_inbox_starts_by_itself(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co", status="warming", started=moment() - timedelta(days=22), created=moment() - timedelta(days=22))
    await tick(db_session, gmail, moment())
    assert (await fresh(db_session, inbox)).status == "active"


async def test_it_never_sends_outside_the_window_or_over_the_cap(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment(hour=20))
    await tick(db_session, gmail, moment(hour=20))
    assert gmail.sent == [] and (await fresh(db_session, draft)).status == "scheduled"
    assert draft.scheduled_for == moment(hour=8, days=1)
    await tick(db_session, gmail, moment(hour=7, days=1))
    assert gmail.sent == []
    # Saturday isn't a working day, wherever the clock is.
    assert (await tick(db_session, gmail, moment(hour=8, days=1)))["sent"] == 1

    other, later, _ = await scene(db_session, first="Sam")
    first, second = await inboxes_of(db_session, other)
    for inbox in (first, second):
        inbox.sent_today, inbox.counted_on, inbox.daily_cap = 30, moment().date(), 30
    full = await approved(db_session, other, later, moment())
    before = len(gmail.sent)
    await tick(db_session, gmail, moment())
    await fresh(db_session, full)
    assert len(gmail.sent) == before and full.status == "approved" and full.capacity_wait and full.send_note == placing.FULL
    assert full.scheduled_for == moment(hour=8, days=1)
    card = await page.card_of(db_session, full.id)
    assert card.capacity_wait and card.send_note == placing.FULL
    # The next day there's room, and the first send of that day goes.
    assert (await tick(db_session, gmail, moment(days=1)))["sent"] >= 1 and len(gmail.sent) == before + 1


async def test_manual_sends_use_up_the_cap(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    for inbox in await inboxes_of(db_session, rep):
        inbox.sent_today, inbox.sent_today_manual, inbox.counted_on, inbox.daily_cap = 20, 10, moment().date(), 30
    await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    assert gmail.sent == []


async def test_one_email_per_inbox_with_a_gap_between(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    drafts = []
    for first in ("Dana", "Sam", "Lee"):
        _, contact, _ = await scene(db_session, first=first, rep=rep)
        drafts.append(await approved(db_session, rep, contact, moment()))
    await tick(db_session, gmail, moment())
    assert len(gmail.sent) == 1
    await fresh(db_session, inbox)
    gap = inbox.next_send_at - moment()
    assert timedelta(minutes=3) <= gap <= timedelta(minutes=8)
    await tick(db_session, gmail, moment() + timedelta(minutes=2))
    assert len(gmail.sent) == 1
    await tick(db_session, gmail, moment() + timedelta(minutes=9))
    assert len(gmail.sent) == 2


async def test_the_first_email_goes_from_the_emptiest_inbox_and_the_rest_stay_on_it(db_session, gmail):
    rep, contact, enrollment = await scene(db_session, [new_step(), reply_step(), new_step(wait=1), reply_step()])
    busy, empty = await inboxes_of(db_session, rep)
    busy.sent_today, busy.counted_on = 12, moment().date()
    first = await approved(db_session, rep, contact, moment(), subject="Time to value")
    await tick(db_session, gmail, moment())
    await fresh(db_session, first)
    assert first.status == "sent" and first.outreach_inbox_id == empty.id and first.gmail_thread_id == "t1" and first.rfc_message_id == "<g1@mail.test>"
    message = gmail.sent[0]["message"]
    assert message["From"] == f"Ada Rep <{empty.email}>" and message["To"] == (await db_session.get(ProspectRecord, contact)).email and message["Subject"] == "Time to value" and gmail.sent[0]["thread_id"] is None
    assert "In-Reply-To" not in message

    # The other inbox has more room now, and it doesn't matter.
    empty.sent_today, busy.sent_today = 25, 0
    when = moment(days=1)
    second = await approved(db_session, rep, contact, when, subject=None)
    await tick(db_session, gmail, when)
    await fresh(db_session, second)
    assert second.outreach_inbox_id == empty.id and second.gmail_thread_id == "t1" and gmail.sent[1]["thread_id"] == "t1"
    message = gmail.sent[1]["message"]
    assert message["Subject"] == "Re: Time to value" and message["In-Reply-To"] == "<g1@mail.test>" and message["References"] == "<g1@mail.test>"

    # A step set to start a new thread does, from the same inbox.
    when = moment(days=8)
    third = await approved(db_session, rep, contact, when, subject="A different angle")
    await tick(db_session, gmail, when)
    await fresh(db_session, third)
    assert third.outreach_inbox_id == empty.id and gmail.sent[2]["thread_id"] is None and "In-Reply-To" not in gmail.sent[2]["message"]
    when = moment(days=9)
    fourth = await approved(db_session, rep, contact, when, subject=None)
    await tick(db_session, gmail, when)
    message = gmail.sent[3]["message"]
    assert gmail.sent[3]["thread_id"] == "t3" and message["Subject"] == "Re: A different angle" and message["In-Reply-To"] == "<g3@mail.test>"
    assert (await fresh(db_session, enrollment)) is not None and (await fresh(db_session, fourth)).status == "sent"


async def test_a_follow_up_waits_rather_than_changing_inbox(db_session, gmail):
    rep, contact, _ = await scene(db_session, [new_step(), reply_step()])
    first = await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    used = await db_session.get(_i, (await fresh(db_session, first)).outreach_inbox_id)
    used.status, used.paused_reason = "paused", "Bounces"
    when = moment(days=1)
    second = await approved(db_session, rep, contact, when, subject=None)
    await tick(db_session, gmail, when)
    await fresh(db_session, second)
    assert len(gmail.sent) == 1 and second.status == "approved" and "can't send right now" in second.send_note and not second.capacity_wait


async def test_follow_ups_get_the_room_before_new_people(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    _, old, _ = await scene(db_session, [new_step(), reply_step()], rep=rep)
    await approved(db_session, rep, old, moment())
    await tick(db_session, gmail, moment())
    _, new, _ = await scene(db_session, first="Sam", rep=rep)
    await approved(db_session, rep, new, moment())
    followup = await approved(db_session, rep, old, moment(), subject=None)
    await fresh(db_session, inbox)
    inbox.sent_today, inbox.daily_cap, inbox.counted_on, inbox.next_send_at = 29, 30, moment().date(), None
    await sender.plan(db_session, moment(hour=8))
    await db_session.flush()
    await fresh(db_session, followup)
    assert followup.status == "scheduled"
    waiting = await draft_of(db_session, new, "approved")
    assert waiting is not None and waiting.capacity_wait


async def _heard_once(db_session, gmail, rep, name: str):
    """Someone who has had the first email, so what's next for them is a follow-up."""
    _, person_id, _ = await scene(db_session, [new_step(), reply_step()], rep=rep, first=name)
    await approved(db_session, rep, person_id, moment())
    await tick(db_session, gmail, moment())
    for inbox in await inboxes_of(db_session, rep):
        inbox.next_send_at = None  # the gap between two emails from one inbox doesn't matter here
    return person_id


async def test_a_follow_up_due_takes_the_place_of_a_new_persons_first_email_placed_earlier(db_session, gmail):
    """Rakesh, 12 Nov: the day's room goes to what's already due, then to the extras. Before, a first email approved and placed earlier held its place and the follow-up waited."""
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    old = await _heard_once(db_session, gmail, rep, "Old")
    _, new, _ = await scene(db_session, first="Sam", rep=rep)
    first_email = await approved(db_session, rep, new, moment())
    await fresh(db_session, inbox)
    inbox.sent_today, inbox.daily_cap, inbox.counted_on, inbox.next_send_at = 29, 30, moment().date(), None
    await sender.plan(db_session, moment(hour=8))
    await db_session.flush()
    assert (await fresh(db_session, first_email)).status == "scheduled"  # the new person's email took the one place left
    followup = await approved(db_session, rep, old, moment(hour=9), subject=None)  # a follow-up comes due after
    await sender.plan(db_session, moment(hour=9))
    await db_session.flush()
    await fresh(db_session, followup), await fresh(db_session, first_email)
    assert followup.status == "scheduled" and followup.outreach_inbox_id == inbox.id
    assert first_email.status == "approved" and first_email.capacity_wait and first_email.send_note == placing.FULL


async def test_a_follow_up_not_due_until_tomorrow_leaves_todays_first_email_where_it_is(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    old = await _heard_once(db_session, gmail, rep, "Old")
    _, new, _ = await scene(db_session, first="Sam", rep=rep)
    first_email = await approved(db_session, rep, new, moment())
    await fresh(db_session, inbox)
    inbox.sent_today, inbox.daily_cap, inbox.counted_on, inbox.next_send_at = 29, 30, moment().date(), None
    await sender.plan(db_session, moment(hour=8))
    await db_session.flush()
    placed_for = (await fresh(db_session, first_email)).scheduled_for
    assert first_email.status == "scheduled"
    followup = await approved(db_session, rep, old, moment(hour=9), subject=None)
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE id = (SELECT run_id FROM outreach_draft WHERE id = :d)"), {"due": moment(days=1, hour=10), "d": followup.id})
    await sender.plan(db_session, moment(hour=9))
    await db_session.flush()
    await fresh(db_session, followup), await fresh(db_session, first_email)
    assert first_email.status == "scheduled" and first_email.scheduled_for == placed_for  # nobody's place is taken for nothing
    assert followup.status == "approved" and followup.capacity_wait and followup.scheduled_for.date() == moment(days=1).date()  # as before: waits for tomorrow, when it's due


async def test_the_oldest_follow_up_due_goes_first_and_a_new_first_email_still_goes_when_none_is_due(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    older, newer = await _heard_once(db_session, gmail, rep, "Older"), await _heard_once(db_session, gmail, rep, "Newer")
    for person_id, hours in ((older, 6), (newer, 2)):  # when each follow-up is due
        await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE status = 'waiting' AND enrollment_id IN (SELECT id FROM enrollments WHERE contact_id = :c)"), {"due": moment() - timedelta(hours=hours), "c": person_id})
    _, new, _ = await scene(db_session, first="Sam", rep=rep)
    first_email = await approved(db_session, rep, new, moment())
    a = await approved(db_session, rep, older, moment(), subject=None)
    b = await approved(db_session, rep, newer, moment(), subject=None)
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE id = (SELECT run_id FROM outreach_draft WHERE id = :d)"), {"due": moment() - timedelta(hours=6), "d": a.id})
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE id = (SELECT run_id FROM outreach_draft WHERE id = :d)"), {"due": moment() - timedelta(hours=2), "d": b.id})
    await fresh(db_session, inbox)
    inbox.sent_today, inbox.daily_cap, inbox.counted_on, inbox.next_send_at = 28, 30, moment().date(), None  # two places left
    await sender.plan(db_session, moment(hour=8))
    await db_session.flush()
    await fresh(db_session, a), await fresh(db_session, b), await fresh(db_session, first_email)
    assert a.status == "scheduled" and b.status == "scheduled" and first_email.status == "approved" and first_email.capacity_wait  # the two due go before the extra
    assert a.scheduled_for <= b.scheduled_for  # and the oldest due first
    inbox.sent_today = 20  # with room for all, the new person's first email goes too
    await sender.plan(db_session, moment(hour=9))
    await db_session.flush()
    assert (await fresh(db_session, first_email)).status == "scheduled"


async def test_a_campaign_email_with_formatting_keeps_it_with_a_clean_plain_part_too(db_session, gmail):
    rep, contact, enrollment = await scene(db_session, [new_step(), reply_step()])
    await approved(db_session, rep, contact, moment(), body="**Worth** a look: [our video](https://x.example/v)")
    await tick(db_session, gmail, moment())
    message = gmail.sent[0]["message"]
    assert message.get_content_type() == "multipart/alternative" and "Worth a look: our video (https://x.example/v)" in gmail.sent[0]["text"]
    html = message.get_body(preferencelist=("html",)).get_content()
    assert '<strong>Worth</strong> a look: <a href="https://x.example/v">our video</a>' in html and "style=" not in html and "<img" not in html


async def test_a_campaign_email_with_no_formatting_stays_plain_text_alone(db_session, gmail):
    rep, contact, enrollment = await scene(db_session, [new_step(), reply_step()])
    await approved(db_session, rep, contact, moment(), body="Is onboarding slow at Acme? See https://x.example/v.")
    await tick(db_session, gmail, moment())
    message = gmail.sent[0]["message"]
    assert not message.is_multipart() and message.get_content_type() == "text/plain"


async def test_what_goes_out_has_the_signature_and_ps_and_is_logged(db_session, gmail):
    rep, contact, enrollment = await scene(db_session, [new_step(), reply_step()])
    for inbox in await inboxes_of(db_session, rep):
        inbox.signature = "Ada Rep\nBeacon"
    draft = await approved(db_session, rep, contact, moment(), body="Is onboarding slow at Acme?")
    await tick(db_session, gmail, moment())
    words = gmail.sent[0]["text"]
    assert words.index("Is onboarding slow") < words.index("Ada Rep") < words.index("P.S.")
    assert gmail.sent[0]["message"].get_content_type() == "text/plain" and "<" not in words
    row = (await db_session.execute(text("select type, medium, source, email_subject, email_message_id, created_by_id, content, metadata from activities where contact_id = :c"), {"c": contact})).one()
    assert row.type == "email" and row.medium == "email" and row.source == "campaign" and row.email_subject == "Quick question" and row.email_message_id == "<g1@mail.test>" and row.created_by_id == rep.user_id and "onboarding" in row.content and row.metadata["draft_id"] == str(draft.id)
    # The campaign moved on, with the next step waiting for its own draft.
    runs = (await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number).execution_options(populate_existing=True))).all()
    assert [run.status for run in runs] == ["sent", "waiting"] and runs[0].message_id == "<g1@mail.test>"
    assert (await draft_of(db_session, contact)) is not None
    assert (await db_session.get(_i, draft.outreach_inbox_id)).sent_today == 1


async def test_two_links_are_refused_when_approving_and_held_if_they_got_past(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "See https://a.example and https://b.example", "Hi")
    with pytest.raises(Unprocessable, match="one link"):
        await actions.approve(db_session, rep, draft.id, moment())
    draft.body = "See https://a.example"
    await actions.approve(db_session, rep, draft.id, moment())
    await sender.plan(db_session, moment())
    draft.body = "See https://a.example and https://b.example"
    await tick(db_session, gmail, moment())
    assert gmail.sent == [] and (await fresh(db_session, draft)).status == "held" and "one link" in draft.hold_reason


async def test_nobody_outside_the_list_is_reached_outside_production(db_session, gmail, monkeypatch):
    assert may_reach("dana@acme.example") and not may_reach("dana@elsewhere.example") and not may_reach(None)
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "only@acme.example")
    assert may_reach("Only@Acme.example") and not may_reach("dana@acme.example")
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert gmail.sent == [] and draft.status == "held" and draft.hold_reason == BLOCKED_NOTE
    assert (await db_session.get(_i, draft.outreach_inbox_id)).sent_today == 0
    monkeypatch.setattr(get_settings(), "environment", "production")
    assert may_reach("anyone@elsewhere.example")


async def test_stop_rules_are_checked_at_the_last_moment(db_session, gmail):
    rep, contact, enrollment = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await sender.plan(db_session, moment())
    await db_session.commit()
    row = await db_session.get(ProspectRecord, contact)
    row.do_not_contact = True
    await tick(db_session, gmail, moment())
    assert gmail.sent == [] and (await fresh(db_session, enrollment)).status == "stopped" and enrollment.stop_reason == "do_not_contact" and (await fresh(db_session, draft)).status == "discarded"


async def test_an_address_at_another_company_holds_it_and_says_why(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await sender.plan(db_session, moment())
    (await db_session.get(ProspectRecord, contact)).email_status = "elsewhere"
    await tick(db_session, gmail, moment())
    assert gmail.sent == [] and (await fresh(db_session, draft)).status == "held" and draft.hold_reason == ELSEWHERE_HOLD


async def test_a_bad_address_found_just_before_it_goes_holds_it(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await sender.plan(db_session, moment())
    (await db_session.get(ProspectRecord, contact)).email_status = "bounced"
    await tick(db_session, gmail, moment())
    assert gmail.sent == [] and (await fresh(db_session, draft)).status == "held" and draft.hold_reason == BOUNCE_HOLD


async def test_cancelling_works_until_its_taken(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await sender.plan(db_session, moment())
    card = await actions.unapprove(db_session, rep, draft.id, moment())
    assert card.status == "draft" and card.scheduled_for is None and card.inbox_email is None
    await actions.approve(db_session, rep, draft.id, moment())
    await sender.plan(db_session, moment())
    assert len(await sender.claim(db_session, moment())) == 1
    with pytest.raises(Unprocessable, match="too late"):
        await actions.unapprove(db_session, rep, draft.id, moment())


# When it doesn't work


async def test_a_gmail_hiccup_tries_again_and_gives_the_count_back(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    gmail.fail_send = GmailError("Gmail couldn't send it (500).", status=500)
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert draft.status == "scheduled" and draft.claimed_at is None and draft.scheduled_for == moment() + timedelta(minutes=30)
    assert (draft.delivery_state, draft.next_attempt_at) == ("retrying", moment() + timedelta(minutes=30)) and "Gmail didn't accept" in draft.reason_text
    inbox = await db_session.get(_i, draft.outreach_inbox_id)
    assert inbox.sent_today == 0 and inbox.last_error
    run = await db_session.get(RunRecord, draft.run_id)
    assert run.status == "waiting"
    gmail.fail_send = None
    inbox.next_send_at = None
    assert (await tick(db_session, gmail, moment() + timedelta(minutes=29)))["sent"] == 0
    assert (await tick(db_session, gmail, moment() + timedelta(minutes=30)))["sent"] == 1
    await fresh(db_session, draft)
    assert (draft.status, draft.delivery_state, draft.next_attempt_at) == ("sent", None, None)


async def test_after_three_failures_or_a_permanent_one_a_rep_decides(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    gmail.fail_send = GmailError("Gmail couldn't send it (400).", status=400, permanent=True)
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert draft.status == "failed" and "400" in draft.error
    run = await db_session.get(RunRecord, draft.run_id)
    assert run.status == "attention"
    review = await page.build(db_session, rep, None, "UTC", moment())
    assert [card.id for card in review.needs_you] == [draft.id] and review.needs_you[0].delivery_state == "needs_you"
    gmail.fail_send = None
    card = await actions.retry(db_session, rep, draft.id, moment())
    assert card.status == "approved" and card.error is None and (await db_session.get(RunRecord, draft.run_id)).status == "waiting"
    # The inbox that tried waits its random 3 to 8 minutes before the next send, as after any send. Placing may pick it
    # again, so look once that gap is past, or it depends on which inbox the planner took.
    assert (await tick(db_session, gmail, moment() + timedelta(minutes=SEND_GAP_MINUTES[1] + 1)))["sent"] == 1


async def test_a_limit_from_gmail_pauses_the_inbox_and_tells_people(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "inbox_paused"))
    assert rule is not None and rule.recipients["owner"] is True
    draft = await approved(db_session, rep, contact, moment())
    gmail.fail_send = GmailError("Gmail says this inbox has hit a limit (dailyLimitExceeded).", status=403, limited=True)
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    inbox = await db_session.get(_i, draft.outreach_inbox_id)
    assert inbox.status == "paused" and "limit" in inbox.paused_reason and inbox.sent_today == 0 and draft.status == "approved" and draft.claimed_at is None
    sent = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "outreach.inbox_paused"))).all()
    assert sent and inbox.email in sent[0].body


async def test_a_lost_grant_disconnects_the_inbox(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    gmail.fail_send = GmailError("Gmail couldn't send it (401).", status=401, reconnect=True)
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    inbox = await db_session.get(_i, draft.outreach_inbox_id)
    assert inbox.status == "disconnected" and inbox.oauth_refresh_token is None and draft.status == "approved"


async def test_once_gmail_has_it_a_failure_never_sends_it_again(db_session, gmail, monkeypatch):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())

    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("the database went away")

    monkeypatch.setattr(sender, "_record", broken)
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert len(gmail.sent) == 1 and draft.status == "sent" and draft.gmail_message_id == "g1" and "recording it failed" in draft.error
    await tick(db_session, gmail, moment() + timedelta(minutes=9))
    assert len(gmail.sent) == 1


async def test_a_worker_that_vanished_never_sends_it_twice(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await sender.plan(db_session, moment())
    assert len(await sender.claim(db_session, moment())) == 1
    await db_session.commit()
    assert gmail.sent == []
    await tick(db_session, gmail, moment() + timedelta(minutes=5))
    assert gmail.sent == [] and (await fresh(db_session, draft)).status == "scheduled"
    await tick(db_session, gmail, moment() + timedelta(minutes=16))
    await fresh(db_session, draft)
    assert gmail.sent == [] and draft.status == "failed" and "may or may not have gone" in draft.error


# What comes back


async def sent_scene(session, gmail: FakeGmail, *, steps: list[StepIn] | None = None, **fields: Any):
    """One inbox, as FakeGmail hands new mail to whichever inbox asks first."""
    rep = await rep_actor(session, inboxes=1)
    rep, contact, enrollment = await scene(session, steps or [new_step(), reply_step()], rep=rep, **fields)
    draft = await approved(session, rep, contact, moment())
    await tick(session, gmail, moment())
    await fresh(session, draft)
    assert draft.status == "sent"
    inbox = await session.get(_i, draft.outreach_inbox_id)
    inbox.history_id = "100"
    return rep, contact, enrollment, draft, inbox


async def test_a_reply_is_stored_and_matched_by_thread_then_sender(db_session, gmail):
    rep, contact, enrollment, draft, _ = await sent_scene(db_session, gmail)
    gmail.arrives("r1", thread_id=draft.gmail_thread_id, from_="Dana <someone.else@acme.example>", subject="Re: Quick question", message_id="<r1@x>", text_body="Tell me more")
    assert (await read_mail(db_session, gmail, moment(hour=15)))["failed"] == 0
    row = (await db_session.execute(text("select email_from, content, metadata, created_by_id from activities where contact_id = :c and email_message_id = '<r1@x>'"), {"c": contact})).one()
    assert row.content == "Tell me more" and row.metadata["event"] == "reply_received" and row.created_by_id is None
    assert (await fresh(db_session, enrollment)).status == "stopped" and enrollment.stop_reason == "replied"
    # Read again, it's the same reply.
    gmail.new.append("r1")
    await read_mail(db_session, gmail, moment(hour=16))
    assert (await db_session.execute(text("select count(*) from activities where email_message_id = '<r1@x>'"))).scalar() == 1

    other_rep, other, other_enrollment, _, inbox = await sent_scene(db_session, gmail)
    address = (await db_session.get(ProspectRecord, other)).email
    gmail.arrives("r2", thread_id="an-unrelated-thread", from_=f"Sam <{address}>", subject="A separate email", message_id="<r2@x>", text_body="Saw your note")
    await read_mail(db_session, gmail, moment(hour=17))
    assert (await fresh(db_session, other_enrollment)).status == "stopped" and other_rep is not None and inbox is not None


async def test_an_out_of_office_pauses_rather_than_stops(db_session, gmail):
    _, _, enrollment, draft, _ = await sent_scene(db_session, gmail)
    gmail.arrives("o1", thread_id=draft.gmail_thread_id, from_="Dana <dana@acme.example>", subject="Automatic reply: Quick question", message_id="<o1@x>", auto_submitted="auto-replied", text_body="Out until 20 December")
    await read_mail(db_session, gmail, moment(hour=15))
    assert (await fresh(db_session, enrollment)).status == "paused"


async def test_warm_up_traffic_touches_nothing(db_session, gmail):
    _, _, enrollment, _, inbox = await sent_scene(db_session, gmail)
    gmail.arrives("w1", thread_id="warm", from_="warm@warmup.example", subject="Hello friend", message_id="<w1@x>", text_body="warm")
    gmail.arrives("w2", labels=("SENT",), thread_id="warm", to="warm@warmup.example", subject="Re: Hello friend", message_id="<w2@x>", text_body="warm")
    gmail.arrives("w3", thread_id="warm", from_="mailer-daemon@googlemail.com", subject="Delivery Status Notification", x_failed_recipients="warm@warmup.example", text_body="Address not found")
    before = inbox.sent_today_manual
    await read_mail(db_session, gmail, moment(hour=15))
    await fresh(db_session, inbox)
    assert inbox.sent_today_manual == before and inbox.bounces_7d == 0 and inbox.status == "active" and (await fresh(db_session, enrollment)).status == "active"


async def test_our_own_sends_arent_counted_as_manual(db_session, gmail):
    _, contact, _, draft, inbox = await sent_scene(db_session, gmail)
    address = (await db_session.get(ProspectRecord, contact)).email
    gmail.arrives(draft.gmail_message_id, labels=("SENT",), thread_id=draft.gmail_thread_id, to=address, subject="Quick question", message_id=draft.rfc_message_id, text_body="Hello")
    await read_mail(db_session, gmail, moment(hour=15))
    assert (await fresh(db_session, inbox)).sent_today_manual == 0


async def test_a_manual_send_counts_and_links_back_to_its_draft(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=1)
    rep, contact, enrollment = await scene(db_session, [new_step(), new_step(wait=1)], rep=rep)
    address = (await db_session.get(ProspectRecord, contact)).email
    for inbox in await inboxes_of(db_session, rep):
        inbox.sent_today, inbox.counted_on, inbox.daily_cap, inbox.history_id = 30, moment().date(), 30, "100"
    draft = await approved(db_session, rep, contact, moment())
    with pytest.raises(Unprocessable, match="once its inboxes are full"):
        await actions.send_manually(db_session, rep, draft.id, moment())
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert draft.capacity_wait
    link = await actions.send_manually(db_session, rep, draft.id, moment())
    assert link.url.startswith(f"https://mail.google.com/mail/u/{link.inbox_email.replace('@', '%40')}/") and "su=Quick+question" in link.url and "P.S." not in link.url.split("&body=")[0] and "Hello+Dana" in link.url and "body=" in link.url
    assert draft.status == "approved" and gmail.sent == []
    gmail.arrives("m1", labels=("SENT",), thread_id="tm", to=f"Dana <{address}>", subject="Quick question", message_id="<m1@x>", text_body="Hello Dana")
    await read_mail(db_session, gmail, moment(hour=15))
    await fresh(db_session, draft)
    inbox = await db_session.get(_i, draft.outreach_inbox_id)
    assert draft.status == "sent" and draft.gmail_thread_id == "tm" and draft.rfc_message_id == "<m1@x>" and not draft.capacity_wait and inbox.sent_today_manual == 1
    assert (await fresh(db_session, enrollment)).current_step == 2
    # Later emails stay on that inbox.
    assert await sender.sticky_inbox(db_session, contact, inbox.user_id) == inbox.id


async def test_a_manual_send_nobody_asked_for_still_counts(db_session, gmail):
    _, contact, _, _, inbox = await sent_scene(db_session, gmail)
    address = (await db_session.get(ProspectRecord, contact)).email
    gmail.arrives("m2", labels=("SENT",), thread_id="tn", to=address, subject="Checking in", message_id="<m2@x>", text_body="Hi")
    await read_mail(db_session, gmail, moment(hour=15))
    assert (await fresh(db_session, inbox)).sent_today_manual == 1
    row = (await db_session.execute(text("select source, created_by_id from activities where email_message_id = '<m2@x>'"))).one()
    assert row.source == "manual" and row.created_by_id == inbox.user_id


async def test_a_bounce_marks_the_address_holds_what_waits_and_starts_a_fix(db_session, gmail, monkeypatch):
    monkeypatch.setattr(queueing, "automatic_allowed", lambda: True)
    slot = await db_session.get(StudioJobSlotRecord, "prospecting.fix")
    slot.studio_id, slot.enabled = "wf-prospect", True
    await db_session.flush()
    rep, contact, enrollment, draft, inbox = await sent_scene(db_session, gmail, steps=[new_step(), reply_step(), StepIn(kind="call", wait_amount=1, title="Call", notes="Call")])
    following = await written(db_session, contact, "Following up", None)
    gmail.arrives("b1", thread_id=draft.gmail_thread_id, from_="mailer-daemon@googlemail.com", subject="Delivery Status Notification (Failure)", text_body="Address not found")
    await read_mail(db_session, gmail, moment(hour=15))
    await fresh(db_session, draft)
    row = await db_session.get(ProspectRecord, contact)
    await db_session.refresh(row)
    assert row.email_status == "bounced" and draft.status == "failed" and draft.bounced_at is not None and (await db_session.get(RunRecord, draft.run_id)).status == "bounced"
    await fresh(db_session, following)
    assert following.status == "held" and following.hold_reason == BOUNCE_HOLD
    # Only a stop reason for older sequences: LinkedIn and calls can still reach them here.
    assert (await fresh(db_session, enrollment)).status == "active" and await engine.settings(db_session) is not None
    fix = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == "prospecting.fix", StudioRunRecord.request["mode"].astext == "fix_contact"))
    assert fix is not None and fix.status == "queued" and fix.request["contact_id"] == str(contact)
    assert (await fresh(db_session, inbox)).sent_7d == 1 and inbox.bounces_7d == 1
    review = await page.build(db_session, rep, None, "UTC", moment(hour=15))
    assert any(card.id == draft.id and card.bounced for card in review.sent_today)
    # Read twice, it's one bounce.
    gmail.new.append("b1")
    await read_mail(db_session, gmail, moment(hour=16))
    assert (await fresh(db_session, inbox)).bounces_7d == 1

    # Prospecting found a new address: the held draft is back for a rep to read.
    row.email, row.email_status = "dana.new@acme.example", "valid"
    await tick(db_session, gmail, moment(hour=17))
    await fresh(db_session, following)
    assert following.status == "draft" and following.hold_reason is None


async def test_a_bounce_is_found_by_its_address_when_the_thread_doesnt_match(db_session, gmail):
    _, contact, _, draft, _ = await sent_scene(db_session, gmail)
    address = (await db_session.get(ProspectRecord, contact)).email
    gmail.arrives("b2", thread_id="not-ours", from_="postmaster@acme.example", subject="Undeliverable", x_failed_recipients=address, text_body="Nope")
    await read_mail(db_session, gmail, moment(hour=15))
    assert (await fresh(db_session, draft)).status == "failed"


async def test_when_gmail_forgets_our_place_it_reads_the_last_two_days(db_session, gmail):
    _, _, enrollment, draft, _ = await sent_scene(db_session, gmail)
    gmail.arrives("r9", thread_id=draft.gmail_thread_id, from_="Dana <dana@acme.example>", subject="Re: Quick question", message_id="<r9@x>", text_body="Yes")
    gmail.new.clear()
    gmail.too_old = True
    assert (await read_mail(db_session, gmail, moment(hour=15)))["failed"] == 0
    assert (await fresh(db_session, enrollment)).status == "stopped"


async def test_a_first_read_only_marks_the_place(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co", history=None)
    gmail.arrives("old", thread_id="x", from_="someone@else.example", subject="Old mail", text_body="Old")
    assert (await read_mail(db_session, gmail, moment()))["messages"] == 0
    assert (await fresh(db_session, inbox)).history_id == "100" and inbox.last_synced_at is not None


# Inbox health


async def test_over_two_percent_pauses_it_and_only_an_admin_resumes(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=0)
    admin = await admin_actor(db_session)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    _, contact, enrollment = await scene(db_session, rep=rep)
    when = moment()

    async def add(count: int, *, bounced: int = 0) -> None:
        for index in range(count):
            db_session.add(_d(id=uuid.uuid4(), enrollment_id=enrollment.id, contact_id=contact, channel="email", status="sent", outreach_inbox_id=inbox.id, sent_at=when, bounced_at=when if index < bounced else None, created_at=when, updated_at=when))
        await db_session.flush()

    conf = outreach_settings({})
    assert conf["bounce_min_sends"] == 50  # Rakesh, 12 Nov: 50, was 20
    await add(49, bounced=2)
    await inbox_health.refresh(db_session, inbox, conf, when)
    assert inbox.status == "active" and inbox.sent_7d == 49  # Too few sends to mean anything.
    await add(1)
    # The number is Settings > Outreach's: one an admin set wins over the default.
    await inbox_health.refresh(db_session, inbox, {**conf, "bounce_min_sends": 60}, when)
    assert inbox.status == "active" and inbox.sent_7d == 50
    await inbox_health.refresh(db_session, inbox, conf, when)
    assert inbox.status == "paused" and "2 bounces in 50" in inbox.paused_reason
    with pytest.raises(Forbidden):
        await inboxes.resume(db_session, rep, inbox.id, when)
    # Disconnecting and connecting again doesn't get round it.
    await inboxes.disconnect(db_session, rep, inbox.id, when)
    assert inbox.status == "disconnected" and inbox.paused_reason
    await _store(db_session, rep, {"outreach": {**outreach_settings(await engine.settings(db_session)), "domains": ["trybeacon.co"]}})
    url, _ = await inboxes.start_connect(db_session, rep, gmail, when)
    await inboxes.finish_connect(db_session, gmail, "code", url.rpartition("=")[2], None, None, when)
    assert (await fresh(db_session, inbox)).status == "paused"
    await inboxes.resume(db_session, admin, inbox.id, when + timedelta(minutes=1))
    await fresh(db_session, inbox)
    assert inbox.status == "active" and inbox.paused_reason is None
    # What came before doesn't pause it straight back.
    await inbox_health.refresh(db_session, inbox, conf, when + timedelta(minutes=5))
    assert inbox.status == "active" and inbox.sent_7d == 0 and inbox.bounces_7d == 0


async def test_exactly_at_the_line_it_keeps_going(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    _, contact, enrollment = await scene(db_session, rep=rep)
    when = moment()
    for index in range(50):
        db_session.add(_d(id=uuid.uuid4(), enrollment_id=enrollment.id, contact_id=contact, channel="email", status="sent", outreach_inbox_id=inbox.id, sent_at=when, bounced_at=when if index == 0 else None, created_at=when, updated_at=when))
    await db_session.flush()
    await inbox_health.refresh(db_session, inbox, outreach_settings({}), when)
    assert inbox.status == "active" and inbox.bounces_7d == 1


async def test_only_an_admin_moves_the_warm_up_date_or_cap(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    admin = await admin_actor(db_session)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co", status="warming", started=moment(), created=moment())
    with pytest.raises(Forbidden):
        await inboxes.change(db_session, rep, inbox.id, InboxChange(warmup_started_on=(moment() - timedelta(days=30)).date()), moment())
    with pytest.raises(Unprocessable, match="future"):
        await inboxes.change(db_session, admin, inbox.id, InboxChange(warmup_started_on=(moment() + timedelta(days=2)).date()), moment())  # A day that hasn't started anywhere on earth.
    await inboxes.change(db_session, admin, inbox.id, InboxChange(warmup_started_on=(moment() - timedelta(days=30)).date(), daily_cap=12), moment())
    assert inbox.status == "active" and inbox.daily_cap == 12
    await inboxes.change(db_session, admin, inbox.id, InboxChange(daily_cap=None), moment())
    assert inbox.daily_cap is None


# Capacity


async def test_campaigns_wait_for_an_inbox_that_can_send(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    conf = await engine.settings(db_session)
    assert await capacity.daily_capacity(db_session, rep.user_id, conf, moment()) == 0
    _, contact, enrollment = await scene(db_session, rep=rep)
    assert enrollment.status == "queued" and contact is not None
    review = await page.build(db_session, rep, None, "UTC", moment())
    assert review.waiting_for_room == 1 and "None of these inboxes" in review.inbox_note
    await make_inbox(db_session, rep, "warming@trybeacon.co", status="warming", started=moment(), created=moment())
    assert await capacity.daily_capacity(db_session, rep.user_id, conf, moment()) == 0
    await make_inbox(db_session, rep, "ready@trybeacon.co")
    assert await capacity.daily_capacity(db_session, rep.user_id, conf, moment()) == 30
    assert (await page.build(db_session, rep, None, "UTC", moment())).inbox_note is None


async def test_a_rep_hears_daily_when_people_are_waiting_for_room(db_session):
    from gtm.modules.notifications import schedule

    rep = await rep_actor(db_session, inboxes=0)
    _, _, enrollment = await scene(db_session, rep=rep)
    assert enrollment.status == "queued"
    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "capacity_short"))
    rule.schedule, rule.last_run_on = {"time": "09:00", "timezone": "UTC"}, None
    await db_session.flush()
    assert await schedule._capacity_short(db_session, await schedule.notification_settings.load(db_session), moment(hour=9)) == 1
    sent = await db_session.scalar(select(NotificationSendRecord).where(NotificationSendRecord.event == "outreach.capacity_short"))
    assert sent is not None and "1 people" in sent.subject and "/review-send" in sent.body
    assert await schedule._capacity_short(db_session, await schedule.notification_settings.load(db_session), moment(hour=9)) == 0


# Small pieces


def test_a_gmail_signature_becomes_plain_text():
    assert text_of_signature('<div dir="ltr">Ada Rep<br>VP &amp; Friend<div>Beacon</div></div>') == "Ada Rep\nVP & Friend\nBeacon"
    assert text_of_signature("") is None


async def test_older_sequences_dont_count_against_or_share_the_outreach_inboxes(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    from gtm.modules.sequences import sending

    count, _last = await sending.sent_since(db_session, rep.user_id, moment() - timedelta(days=1))
    assert count == 0 and len(gmail.sent) == 1
    assert (await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == contact))) is not None
