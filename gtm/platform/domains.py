"""Whose an email address is: Beacon's own domains, and the bulk senders that are nobody's conversation.

beacon.li is the team's mail; beaconli.com, beaconli.co (any beaconli.*) are the outreach domains
Instantly sends from; the team's shared inbox counts too. Engagement reads this one rule, so an email
from any of them is our side of the conversation wherever it's counted.
"""
from __future__ import annotations

import re

from gtm.platform.config import get_settings

OUR_DOMAINS = frozenset({"beacon.li", "beaconli.com", "beaconli.co"})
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


def is_ours(value: object) -> bool:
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
