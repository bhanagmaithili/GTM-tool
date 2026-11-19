"""Which channel a site-level number belongs to, by rule (the metric rows carry no channel: BeaconTrack, Brevo, GA4 and Search Console write site totals).

The rules are generic and ordered, first match wins: a key family maps to the plan channel whose name starts with the given words. The grid shows the rule in the cell, so nobody reads a
site total as a channel's own number. A key no rule names is campaign level or site-wide and belongs to no channel. Nothing here writes anything.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    keys: tuple[str, ...]  # a key equals one of these, or starts with one that ends in '*'
    channel: str  # the plan channel's name starts with these words (case, punctuation and a trailing '(5)' ignored)
    family: str  # what to call the source in the cell
    why: str  # the rule in plain words


RULES: tuple[Rule, ...] = (
    Rule(("aeo_*", "beacontrack_*"), "ai answers", "BeaconTrack", "BeaconTrack measures how AI answers name Beacon, so its numbers are this channel's"),
    Rule(("brevo_*",), "newsletter", "Brevo", "Brevo is the newsletter tool, so its sends and opens are this channel's"),
    Rule(("ga4_referral_sessions_g2", "ga4_referral_sessions_capterra", "ga4_referral_sessions_gartner"), "review sites", "GA4 referrals", "visits from the review sites are this channel's"),
    Rule(("reddit_referral_sessions",), "reddit and communities", "GA4 referrals", "visits from Reddit are this channel's"),
    Rule(("ga4_calculator_completions", "ga4_event_roi_calculator_submit"), "roi calculator", "GA4 events", "the calculator's own events are this channel's"),
    Rule(("search_console_*", "ga4_sessions", "ga4_key_events", "ga4_return_visit_share", "ga4_event_*"), "technical seo", "Search Console and GA4 (site-wide)", "site-wide search and visit numbers are shown on the site-fix channel; they are not one channel's own"),
)


def _hit(key: str, pattern: str) -> bool:
    return key.startswith(pattern[:-1]) if pattern.endswith("*") else key == pattern


def rule_for(key: str) -> Rule | None:
    return next((r for r in RULES if any(_hit(key, p) for p in r.keys)), None)


def label(key: str) -> str:
    return key.replace("_", " ")


# Event approvals (event_approvals: kind, status, event_id; no channel field), by the Events module's own rule: a qualification (the go or no-go on attending) is the shortlist's; every other
# kind is money or terms for one event, so it belongs to that event's own channel, read from the event's type and format. Read only.
def approval_channel(kind: str, event_type: str | None, event_format: str | None) -> str | None:
    if kind == "qualification":
        return "upcoming events"
    if event_type == "webinar":
        return "webinars"
    if event_type == "roundtable":
        return "fireside chats" if "fireside" in (event_format or "").lower() else "roundtables and dinners"
    return "tradeshows"
