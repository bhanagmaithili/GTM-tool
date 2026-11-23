"""Aliases of any mailbox the rep has connected (Rakesh, 12 Nov: "add aliases support for beaconli.com as well. Right now the support is
only there for beacon.li"): a second mailbox in Settings > Connections, or an outreach inbox with its own Google login, carries aliases as
the first beacon.li mailbox does. Each alias keeps the mailbox it was found in: its token sends it and its daily limit is shared."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text

from gtm.integrations.gmail import GmailError, MailMessage
from gtm.modules.outreach import alias_find, alias_sync, aliases, capacity, inbox_limits, inbox_sync, inboxes, main_mailbox
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform.auth import Actor
from tests.gtm.test_gtm_outreach import make_inbox, rep_actor
from tests.gtm.test_gtm_outreach_aliases import FULL_SCOPES, AliasGmail, alias_of, connect_main, outreach_domains
from tests.gtm.test_gtm_outreach_sending import approved, fresh, moment, new_step, reachable, scene, sessions_of, tick, workspace_in_utc  # noqa: F401

_i = OutreachInboxRecord
SECOND = [
    {"sendAsEmail": "ada@beaconli.com", "isPrimary": True, "verificationStatus": "accepted", "displayName": "Ada Rep"},
    {"sendAsEmail": "ada.sales@beaconli.com", "displayName": "Ada in Sales", "verificationStatus": "accepted", "signature": "<div>Ada<br>Sales</div>"},
    {"sendAsEmail": "ada@beacon.li", "verificationStatus": "accepted"},
    {"sendAsEmail": "ada.new@beaconli.com", "verificationStatus": "pending"},
]


class ParentsGmail(AliasGmail):
    """Each mailbox has its own sendAs list, told apart by the token it's asked with."""

    def __init__(self) -> None:
        super().__init__()
        self.send_as = [item for item in self.send_as if item["sendAsEmail"] != "ada@beaconli.com"]  # the first mailbox: ada@beaconli.co is its usable alias
        self.lists: dict[str, list[dict[str, Any]]] = {"second-access": SECOND, "access-token": SECOND}
        self.broken: set[str] = set()

    async def send_as_list(self, access_token: str) -> list[dict[str, Any]]:
        if access_token in self.broken:
            raise GmailError("Gmail is busy.")
        return list(self.lists.get(access_token, self.send_as))


@pytest.fixture
def gmail() -> ParentsGmail:
    return ParentsGmail()


async def connect_second(session, rep: Actor, address: str = "ada@beaconli.com", token: str = "second-access") -> uuid.UUID:
    connection = uuid.uuid4()
    tokens = {"token": token, "refresh_token": "second-refresh", "scopes": FULL_SCOPES, "expiry": (datetime.utcnow() + timedelta(days=30)).isoformat()}
    await session.execute(text(
        "INSERT INTO user_email_connections (id, user_id, email_address, token_data, backfill_completed, is_active, connected_at, updated_at) "
        "VALUES (:id, :u, :a, CAST(:t AS jsonb), true, true, now() + interval '1 minute', now())"
    ), {"id": connection, "u": rep.user_id, "a": address, "t": json.dumps(tokens)})  # fmt: skip
    return connection


async def two_mailboxes(session) -> tuple[Actor, uuid.UUID, uuid.UUID]:
    rep = await rep_actor(session, inboxes=0)
    first = await connect_main(session, rep)
    second = await connect_second(session, rep)
    await outreach_domains(session, rep)
    return rep, first, second


async def own_login(session, gmail: ParentsGmail) -> tuple[Actor, _i]:
    """A rep with no alias-carrying mailbox in Connections, and an outreach inbox on beaconli.com with its own Google login."""
    rep = await rep_actor(session, inboxes=0)
    await outreach_domains(session, rep)
    inbox = await make_inbox(session, rep, "ada@beaconli.com")
    inbox.scopes = list(FULL_SCOPES)
    await session.flush()
    return rep, inbox


# A. A second mailbox connected in Settings > Connections


async def test_aliases_of_a_second_connected_mailbox_are_offered_and_keep_that_mailbox(db_session, gmail):
    rep, first, second = await two_mailboxes(db_session)
    found = await aliases.options(db_session, rep, gmail, moment())
    assert found.state == "ready" and found.main_email == "ada@beacon.li" and found.mailboxes == ["ada@beacon.li", "ada@beaconli.com"]
    by = {option.address: option for option in found.options}
    assert by["ada@beaconli.co"].usable and by["ada@beaconli.co"].through == "ada@beacon.li"
    assert by["ada.sales@beaconli.com"].usable and by["ada.sales@beaconli.com"].through == "ada@beaconli.com"
    # The second mailbox's own address isn't an alias of it, beacon.li never sends outreach, and an unverified one waits.
    assert not by["ada@beaconli.com"].usable and "main address" in by["ada@beaconli.com"].reason
    assert not by["ada@beacon.li"].usable and not by["ada.new@beaconli.com"].usable and "verified" in by["ada.new@beaconli.com"].reason

    view = await aliases.add(db_session, rep, gmail, "ada.sales@beaconli.com", moment())
    await aliases.add(db_session, rep, gmail, "ada@beaconli.co", moment())
    sales, co = await alias_of(db_session, rep, "ada.sales@beaconli.com"), await alias_of(db_session, rep, "ada@beaconli.co")
    assert (sales.kind, sales.send_via_mailbox_id, sales.send_via_inbox_id, sales.from_name, sales.signature) == ("alias", second, None, "Ada in Sales", "Ada\nSales")
    assert co.send_via_mailbox_id == first
    assert view.inboxes[0].sends_through == "ada@beaconli.com"
    shown = {row.email: row.sends_through for row in (await inboxes.overview(db_session, rep, moment())).inboxes}
    assert shown == {"ada.sales@beaconli.com": "ada@beaconli.com", "ada@beaconli.co": "ada@beacon.li"}
    # Each is sent with the token of the mailbox it was found in.
    assert await inbox_limits.access_token(db_session, gmail, sales, moment()) == "second-access"
    assert await inbox_limits.access_token(db_session, gmail, co, moment()) == "main-access"


async def test_an_email_from_an_alias_of_the_second_mailbox_goes_with_that_mailboxs_token(db_session, gmail):
    rep, _, second = await two_mailboxes(db_session)
    await aliases.add(db_session, rep, gmail, "ada.sales@beaconli.com", moment() - timedelta(days=30))
    rep, contact, _ = await scene(db_session, [new_step()], rep=rep)
    draft = await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert draft.status == "sent" and gmail.tokens == ["second-access"]
    assert gmail.sent[0]["message"]["From"] == "Ada in Sales <ada.sales@beaconli.com>"

    # That mailbox needing reconnecting holds its aliases, and nobody else's.
    await db_session.execute(text("UPDATE user_email_connections SET last_error = 'invalid_grant' WHERE id = :id"), {"id": second})
    _, other, _ = await scene(db_session, [new_step()], rep=rep, first="Sam")
    held = await approved(db_session, rep, other, moment(days=1))
    await tick(db_session, gmail, moment(days=1))
    await fresh(db_session, held)
    assert held.status != "sent" and len(gmail.sent) == 1


async def test_each_connected_mailbox_has_its_own_shared_limit(db_session, gmail):
    rep, _, _ = await two_mailboxes(db_session)
    for address in ("ada.sales@beaconli.com", "ada@beaconli.co"):
        await aliases.add(db_session, rep, gmail, address, moment() - timedelta(days=30))
    await outreach_domains(db_session, rep, alias_mailbox_cap=5)
    conf = outreach_settings(await engine.settings(db_session))
    sales, co = await alias_of(db_session, rep, "ada.sales@beaconli.com"), await alias_of(db_session, rep, "ada@beaconli.co")
    today = inbox_limits.today_of(conf, moment())
    assert await capacity.daily_capacity(db_session, rep.user_id, await engine.settings(db_session), moment()) == 10  # the limit is per mailbox, unchanged, and there are two
    sales.sent_today, sales.counted_on = 5, today
    assert inbox_limits.room_with_mailbox(sales, [sales, co], conf, moment(), today) == 0
    assert inbox_limits.room_with_mailbox(co, [sales, co], conf, moment(), today) == 5  # the other mailbox's day is untouched


async def test_the_daily_look_finds_aliases_under_every_mailbox_and_leaves_alone_what_it_could_not_read(db_session, gmail):
    rep, first, second = await two_mailboxes(db_session)
    counts = await alias_find.find(db_session, rep.user_id, gmail, moment())
    rows = {row.email: row for row in (await db_session.scalars(select(_i).where(_i.user_id == rep.user_id))).all()}
    assert counts["found"] == 2 and {email: (row.status, row.send_via_mailbox_id) for email, row in rows.items()} == {"ada@beaconli.co": ("found", first), "ada.sales@beaconli.com": ("found", second)}
    # The second mailbox can't be read today: its found alias stays. Gone from the first's list: that one stops being offered.
    gmail.broken.add("second-access")
    gmail.send_as = [item for item in gmail.send_as if item["sendAsEmail"] != "ada@beaconli.co"]
    counts = await alias_find.find(db_session, rep.user_id, gmail, moment())
    assert counts["gmail_error"] == 1 and counts["gone"] == 1
    assert rows["ada.sales@beaconli.com"].status == "found" and rows["ada@beaconli.co"].status == "disconnected"


async def test_an_alias_only_ever_goes_through_the_mailbox_it_was_found_in(db_session, gmail):
    rep, _, second = await two_mailboxes(db_session)
    await aliases.add(db_session, rep, gmail, "ada.sales@beaconli.com", moment())
    sales = await alias_of(db_session, rep, "ada.sales@beaconli.com")
    await db_session.execute(text("UPDATE user_email_connections SET is_active = false WHERE id = :id"), {"id": second})
    assert await main_mailbox.of(db_session, rep.user_id, second) is None
    with pytest.raises(GmailError):
        await inbox_limits.access_token(db_session, gmail, sales, moment())  # never the first mailbox's token
    # Connected again, it's the same record, so the alias works again with nothing to do.
    await db_session.execute(text("UPDATE user_email_connections SET is_active = true WHERE id = :id"), {"id": second})
    assert await inbox_limits.access_token(db_session, gmail, sales, moment()) == "second-access"


async def test_a_rep_with_one_mailbox_sees_what_they_did_before(db_session, gmail):
    rep = await rep_actor(db_session, inboxes=2)  # two outreach inboxes that never agreed to alias reading: not parents
    first = await connect_main(db_session, rep)
    await outreach_domains(db_session, rep)
    found = await aliases.options(db_session, rep, gmail, moment())
    assert found.mailboxes == ["ada@beacon.li"] and {option.through for option in found.options} == {"ada@beacon.li"}
    await aliases.add(db_session, rep, gmail, "ada@beaconli.co", moment())
    assert (await alias_of(db_session, rep, "ada@beaconli.co")).send_via_mailbox_id == first
    conf = outreach_settings(await engine.settings(db_session))
    own = (await db_session.scalars(select(_i).where(_i.user_id == rep.user_id, _i.kind != "alias"))).all()
    today = inbox_limits.today_of(conf, moment())
    # A mailbox of its own with no aliases has exactly its own room, whatever else the rep has.
    everything = (await db_session.scalars(select(_i).where(_i.user_id == rep.user_id))).all()
    assert [inbox_limits.room_with_mailbox(inbox, everything, conf, moment(), today) for inbox in own] == [inbox_limits.room(inbox, conf, moment(), today) for inbox in own]


# B. An outreach inbox with its own Google login


async def test_an_outreach_inbox_with_its_own_login_carries_aliases_sent_with_its_token(db_session, gmail):
    rep, inbox = await own_login(db_session, gmail)
    found = await aliases.options(db_session, rep, gmail, moment())
    assert found.state == "ready" and found.mailboxes == ["ada@beaconli.com"]
    by = {option.address: option for option in found.options}
    assert by["ada.sales@beaconli.com"].usable and by["ada.sales@beaconli.com"].through == "ada@beaconli.com"
    assert not by["ada@beaconli.com"].usable  # the inbox itself: already an outreach identity
    view = await aliases.add(db_session, rep, gmail, "ada.sales@beaconli.com", moment() - timedelta(days=30))
    sales = await alias_of(db_session, rep, "ada.sales@beaconli.com")
    assert sales.kind == "alias" and (sales.send_via_mailbox_id, sales.send_via_inbox_id) == (None, inbox.id) and sales.oauth_refresh_token is None
    assert {row.email: row.sends_through for row in view.inboxes} == {"ada@beaconli.com": None, "ada.sales@beaconli.com": "ada@beaconli.com"}
    assert await inbox_limits.access_token(db_session, gmail, sales, moment()) == "access-token"
    # The daily look finds them the same way.
    sales.status = "disconnected"
    await db_session.flush()
    assert (await alias_find.find(db_session, rep.user_id, gmail, moment()))["no_mailbox"] == 0

    inbox.status = "disconnected"
    with pytest.raises(GmailError):
        await inbox_limits.access_token(db_session, gmail, sales, moment())


async def test_an_inboxs_aliases_have_their_own_daily_limit_apart_from_the_inboxs(db_session, gmail):
    """Rakesh, 12 Nov: an outreach inbox's aliases get their own separate daily limit, not the inbox's: the per-main-mailbox one in Settings > Outreach."""
    rep, inbox = await own_login(db_session, gmail)
    gmail.lists["access-token"] = [*SECOND, {"sendAsEmail": "ada.team@beaconli.com", "verificationStatus": "accepted"}]
    for address in ("ada.sales@beaconli.com", "ada.team@beaconli.com"):
        await aliases.add(db_session, rep, gmail, address, moment() - timedelta(days=60))
    await outreach_domains(db_session, rep, alias_mailbox_cap=7)
    settings = await engine.settings(db_session)
    conf = outreach_settings(settings)
    sales, team = await alias_of(db_session, rep, "ada.sales@beaconli.com"), await alias_of(db_session, rep, "ada.team@beaconli.com")
    everything, today, cap = [inbox, sales, team], inbox_limits.today_of(conf, moment()), inbox_limits.cap_today(inbox, conf, moment())
    # The inbox keeps all of its own limit, and its aliases together add the aliases limit on top.
    assert cap > 7 and await capacity.daily_capacity(db_session, rep.user_id, settings, moment()) == cap + 7
    sales.sent_today, sales.counted_on = 4, today
    assert inbox_limits.room_with_mailbox(inbox, everything, conf, moment(), today) == cap  # what an alias sends takes nothing from the inbox
    assert inbox_limits.room_with_mailbox(team, everything, conf, moment(), today) == 3  # and its sibling has what's left of the aliases' day
    inbox.sent_today, inbox.counted_on = cap, today
    assert inbox_limits.room_with_mailbox(inbox, everything, conf, moment(), today) == 0 and inbox_limits.room_with_mailbox(team, everything, conf, moment(), today) == 3
    inbox.daily_cap = 3  # an admin's limit on the inbox is the inbox's alone
    assert inbox_limits.shared_cap(sales, everything, conf, moment()) == 7


# A PAUSED inbox is not here: its aliases keep sending (tests/gtm/test_gtm_outreach_alias_paused_main.py).
@pytest.mark.parametrize("state", ["warming", "disconnected"])
async def test_an_inboxs_aliases_send_nothing_while_the_inbox_cannot(db_session, gmail, state):
    rep, inbox = await own_login(db_session, gmail)
    await aliases.add(db_session, rep, gmail, "ada.sales@beaconli.com", moment() - timedelta(days=60))
    settings = await engine.settings(db_session)
    conf = outreach_settings(settings)
    sales = await alias_of(db_session, rep, "ada.sales@beaconli.com")
    today = inbox_limits.today_of(conf, moment())
    assert inbox_limits.room_with_mailbox(sales, [inbox, sales], conf, moment(), today) > 0
    inbox.status = state
    if state == "warming":
        inbox.warmup_started_at = moment() - timedelta(days=2)
    await db_session.flush()
    assert inbox_limits.room_with_mailbox(sales, [inbox, sales], conf, moment(), today) == 0
    assert await capacity.daily_capacity(db_session, rep.user_id, settings, moment()) == 0


async def test_mail_about_an_alias_read_by_its_inboxs_sync_is_the_aliass(db_session, gmail):
    rep, inbox = await own_login(db_session, gmail)
    await aliases.add(db_session, rep, gmail, "ada.sales@beaconli.com", moment() - timedelta(days=30))
    sales = await alias_of(db_session, rep, "ada.sales@beaconli.com")
    rep, contact_id, _ = await scene(db_session, [new_step()], rep=rep)
    contact = await db_session.get(ProspectRecord, contact_id)
    by_hand = MailMessage(id="m1", thread_id="t1", labels=["SENT"], headers={"from": "Ada <ada.sales@beaconli.com>", "to": contact.email, "subject": "Hello", "message-id": "<m1@mail>"}, text="hi")
    own = MailMessage(id="m2", thread_id="t2", labels=["SENT"], headers={"from": "Ada <ada@beaconli.com>", "to": contact.email, "subject": "Hello", "message-id": "<m2@mail>"}, text="hi")
    assert (await alias_sync.of_inbox(db_session, inbox, by_hand)).id == sales.id and await alias_sync.of_inbox(db_session, inbox, own) is None
    gmail.mail, gmail.new = {"m1": by_hand}, ["m1"]
    await inbox_sync.sync_one(db_session, gmail, inbox, await engine.settings(db_session), moment())
    assert sales.sent_today_manual == 1 and inbox.sent_today_manual == 0 and sales.last_synced_at == moment()
