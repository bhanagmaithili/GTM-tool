"""Aliases found by themselves (Rakesh, 4 Nov: "Alias auto-find"): listed as found, sending nothing and warming nothing until the rep
turns one on with one click. Gmail is a fake throughout."""
from __future__ import annotations

from datetime import timedelta

from gtm.modules.outreach import alias_find, alias_sync, aliases, from_options, inbox_limits, inboxes
from gtm.modules.outreach.vocabulary import INBOX_ACTIVE, INBOX_DISCONNECTED, INBOX_FOUND
import pytest

from tests.gtm.test_gtm_outreach_aliases import AliasGmail, alias_of, alias_rep
from tests.gtm.test_gtm_outreach_sending import approved, moment, reachable, scene, tick, workspace_in_utc  # noqa: F401  (autouse fixtures)


@pytest.fixture
def gmail() -> AliasGmail:
    return AliasGmail()


async def test_the_reps_usable_aliases_are_listed_as_found_once_and_send_nothing_until_turned_on(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=(), inboxes_per_rep=1)
    counts = await alias_find.find(db_session, rep.user_id, gmail, moment())
    await db_session.commit()
    assert counts["found"] == 2
    found = {address: await alias_of(db_session, rep, address) for address in ("ada@beaconli.com", "ada@beaconli.co")}
    assert {inbox.status for inbox in found.values()} == {INBOX_FOUND} and found["ada@beaconli.com"].from_name == "Ada at Beacon"
    # Unverified, off an outreach domain, the main address and beacon.li aren't found.
    for address in ("ada.pending@beaconli.com", "ada@elsewhere.example", "ada@beacon.li", "sales@beacon.li"):
        assert await alias_of(db_session, rep, address) is None
    # Again finds nothing new, and a found one isn't in use: it can't send until the rep turns it on.
    assert (await alias_find.find(db_session, rep.user_id, gmail, moment()))["found"] == 0
    assert all(inbox_limits.cap_today(inbox, {"inbox_cap": 30, "alias_mailbox_cap": 40}, moment()) == 0 for inbox in found.values())
    assert {inbox.status for inbox in (await inboxes.overview(db_session, rep, moment())).inboxes} == {INBOX_FOUND}


async def test_a_found_alias_never_warms_turns_on_sends_or_is_offered_until_the_rep_turns_it_on(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=(), mailboxes=1)  # an ordinary inbox, so the campaign can start
    await alias_find.find(db_session, rep.user_id, gmail, moment() - timedelta(days=60))
    await db_session.commit()
    rep, contact, enrollment = await scene(db_session, rep=rep)
    draft = await approved(db_session, rep, contact, moment())
    # Sixty days on, past any warm-up: the sender tick leaves it found and sends nothing through it.
    await tick(db_session, gmail, moment())
    alias = await alias_of(db_session, rep)
    await db_session.refresh(draft)
    assert alias.status == INBOX_FOUND and alias.sent_7d == 0
    assert draft.outreach_inbox_id != alias.id and not any(item["message"]["From"].endswith("ada@beaconli.com>") or item["message"]["From"] == "ada@beaconli.com" for item in gmail.sent)
    assert all(choice.inbox_id != alias.id for choices in (await from_options.choices(db_session, [(draft, enrollment)], {}, moment())).values() for choice in choices)
    # Its mail isn't routed as an outreach inbox's.
    assert await alias_sync.route(db_session, rep.user_id, _sent_from("ada@beaconli.com")) is None

    # One click: on an outreach domain it sends from today, its ramp starting now.
    clicked = moment()
    await aliases.add(db_session, rep, gmail, "ada@beaconli.com", clicked)
    alias = await alias_of(db_session, rep)
    assert alias.status == INBOX_ACTIVE and alias.warmup_started_at == clicked


async def test_one_that_leaves_gmail_stops_being_offered_and_nothing_is_deleted(db_session, gmail):
    rep = await alias_rep(db_session, gmail, add=())
    await alias_find.find(db_session, rep.user_id, gmail, moment())
    gmail.send_as = [item for item in gmail.send_as if item["sendAsEmail"] != "ada@beaconli.co"]
    counts = await alias_find.find(db_session, rep.user_id, gmail, moment())
    await db_session.commit()
    gone = await alias_of(db_session, rep, "ada@beaconli.co")
    assert counts["gone"] == 1 and gone.status == INBOX_DISCONNECTED and gone.last_error == alias_find.GONE
    assert (await alias_of(db_session, rep)).status == INBOX_FOUND


def _sent_from(address: str):
    from gtm.integrations.gmail import MailMessage

    return MailMessage(id="m1", thread_id="t1", headers={"from": address, "to": "dana@acme.example", "subject": "Hi"}, labels=["SENT"], text="Hi")
