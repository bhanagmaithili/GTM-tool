"""Whose an email address is: Beacon's own domains, and the bulk senders that are nobody's conversation.

beacon.li is the team's mail; beaconli.com, beaconli.co (any beaconli.*) and beaconai.co are the outreach
domains reps rotate through; the team's shared inbox counts too. Engagement reads this one rule, so an email
from any of them is our side of the conversation wherever it's counted.

The one exception is a test prospect: a beacon.li address tagged +testprospect, +testprospect2 or +tp1, so a
person on the team can play a buyer. It counts as outside wherever anyone asks. Gmail delivers it to that
person's own mailbox and their answer comes back from the plain address, so whatever reads mail puts the tag
back with reply_sender or tagged_address_for.
"""
from __future__ import annotations

import re
from collections.abc import Collection

from gtm.platform.config import get_settings

OUR_DOMAINS = frozenset({"beacon.li", "beaconli.com", "beaconli.co", "beaconai.co"})
TEST_PROSPECT_DOMAIN = "beacon.li"
PERSONAL_MAIL = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.co.uk", "outlook.com", "hotmail.com", "hotmail.co.uk", "live.com", "msn.com",
    "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "yandex.com", "zoho.com", "gmx.com", "mail.com", "rediffmail.com", "ymail.com",
})  # fmt: skip
_TEST_TAGS = r"\+(?:testprospect[0-9]*|tp[0-9]+)"
# The same rule for a database's regular expressions.
TEST_PROSPECT_PATTERN = rf"^[^+@]+{_TEST_TAGS}@beacon\.li$"
_TEST_PROSPECT = re.compile(rf"([^+@]+){_TEST_TAGS}@beacon\.li")
_ADDRESS = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w.-]+\.[A-Za-z]{2,}")
_NOISE_LOCAL = {
    "noreply", "no-reply", "donotreply", "do-not-reply", "mailer-daemon", "postmaster", "bounce", "notification",
    "notifications", "newsletter", "marketing", "campaign", "broadcast", "register", "registration", "reservations",
    "events", "event", "updates", "news", "billing", "invoice", "receipts", "accounts", "techcomms", "unsubscribe",
    "alerts",
}  # fmt: skip
_NOISE_SUBDOMAINS = {
    "email", "emails", "mail", "mailer", "mailing", "e", "em", "send", "sending", "sender", "smtp", "mg", "sg",
    "news", "newsletter", "marketing", "mkt", "campaign", "campaigns", "reply", "replies", "bounce", "bounces",
    "notify", "notification", "notifications", "click", "clicks", "link", "links", "list", "lists", "cmail",
    "ccsend", "events",
}  # fmt: skip


def addresses(value: object) -> list[str]:
    """Every address in a header value ("Ana <ana@acme.com>, bo@acme.com"), lowercased."""
    return [found.lower() for found in _ADDRESS.findall(str(value or ""))]


def domain_of(value: object) -> str:
    found = addresses(value)
    return found[0].rsplit("@", 1)[1] if found else ""


def is_personal_mail(value: object) -> bool:
    """A personal mailbox, not a work address, so a campaign doesn't write to it."""
    return domain_of(value) in PERSONAL_MAIL


def is_test_prospect(value: object) -> bool:
    """rakesh+testprospect@beacon.li or rakesh+tp1@beacon.li: someone on the team playing a buyer, so outside us everywhere."""
    found = addresses(value)
    return bool(found) and _TEST_PROSPECT.fullmatch(found[0]) is not None


def mailbox_of(address: object) -> str | None:
    """Where a test address lands: rakesh+tp1@beacon.li gives rakesh@beacon.li. None for any other address."""
    found = addresses(address)
    matched = _TEST_PROSPECT.fullmatch(found[0]) if found else None
    return f"{matched.group(1)}@{TEST_PROSPECT_DOMAIN}" if matched else None


def could_play_a_prospect(sender: object) -> bool:
    """A plain beacon.li address, which is where any of its test addresses land."""
    found = addresses(sender)
    return bool(found) and found[0].rsplit("@", 1)[1] == TEST_PROSPECT_DOMAIN and "+" not in found[0]


def tagged_address_for(recipients: object, sender: str) -> str | None:
    """Which of these recipients is this sender playing: rakesh@beacon.li answering mail to rakesh+tp1@beacon.li is rakesh+tp1@beacon.li."""
    wanted = sender.strip().lower()
    return next((address for address in addresses(recipients) if mailbox_of(address) == wanted), None)


def reply_sender(sender: str, contact_email: object) -> str:
    """Who to record an answer as. Mail to a test address comes back from the plain mailbox with no tag, and that's the test prospect talking."""
    return tagged_address_for(contact_email, sender) or sender


def is_internal_address(value: object, internal: Collection[str]) -> bool:
    """On one of the workspace's internal domains, and not a test prospect."""
    found = addresses(value)
    return bool(found) and not is_test_prospect(found[0]) and found[0].rsplit("@", 1)[1].removeprefix("www.") in internal


def is_ours(value: object) -> bool:
    if is_test_prospect(value):
        return False
    domain = domain_of(value)
    if not domain:
        return False
    shared = domain_of(get_settings().gmail_shared_inbox)
    return domain in OUR_DOMAINS or domain.startswith("beaconli.") or domain == shared


def is_bulk(value: object) -> bool:
    """A bulk, automated or marketing sender: never a real buyer's or rep's touch."""
    found = addresses(value)
    if not found:
        return False
    local, _, domain = found[0].partition("@")
    if local in _NOISE_LOCAL or any(mark in local for mark in ("noreply", "no-reply", "donotreply", "mailer-daemon", "newsletter")):
        return True
    labels = [part for part in domain.split(".") if part]
    if len(labels) >= 3:
        head = labels[0]
        return head in _NOISE_SUBDOMAINS or bool(re.fullmatch(r"(e|em|t|tp|mg|sg|p|cm|mta)\d+", head))
    return False
