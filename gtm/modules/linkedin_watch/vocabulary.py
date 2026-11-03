"""What the LinkedIn watch list, the post store and engage items can be (spec 47)."""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Literal

MAX_ACTIVE = 10
WatchType = Literal["competitor", "influencer"]
# How a watched profile's comment is labelled for the classifier. Only a competitor's can make deal risk (47.8).
ENGAGED_AS = {"competitor": "competitor_comment", "influencer": "influencer_comment"}
COMPETITOR_KINDS = ("competitor_comment", "competitor_reaction")
SIGNADO, WATCH = "signado", "competitor_watch"
# Who an engage item is for (47.2): the account's AE and SDR, the SDR alone, or one person's own list (Rakesh's Thought leadership).
ROUTES = ("account_owner", "ae_sdr", "sdr_only", "rakesh")
THOUGHT_LEADERSHIP = "rakesh"
# Watchtower reports ages the way LinkedIn shows them, so its times are a day either way (handoff 21:45).
SLACK = timedelta(days=1)
# The reader hasn't reported for this long: the card says so.
READER_STALE_AFTER = timedelta(days=2)
PROFILE_URL = re.compile(r"linkedin\.com/in/([^/?#\s]+)", re.IGNORECASE)
POST_URN = re.compile(r"urn:li:(activity|ugcPost|share):(\d+)", re.IGNORECASE)
_AGE = re.compile(r"(\d+)\s*(mo|yr|y|w|d|h|m|s)\b", re.IGNORECASE)
_UNITS = {"s": timedelta(seconds=1), "m": timedelta(minutes=1), "h": timedelta(hours=1), "d": timedelta(days=1), "w": timedelta(weeks=1), "mo": timedelta(days=30), "y": timedelta(days=365), "yr": timedelta(days=365)}


def age_of(text: str | None) -> timedelta | None:
    """LinkedIn's "3d", "2h", "1w", "4mo" or "1yr" as a length of time. None when it doesn't say."""
    found = _AGE.search(text or "")
    return int(found[1]) * _UNITS[found[2].lower()] if found else None

# The Intent Tracking Agent's POSTS mode (47.2): its Studio slot, how many posts go in one call, and how long a call has before its posts go back in line.
CLASSIFY_SLOT = "intent.agent_direct"
CLASSIFY_BATCH = 15
CLASSIFY_IN_FLIGHT = 3
CLASSIFY_WAITS = timedelta(minutes=30)
# A post the agent keeps failing on stays in the store, unclassified, and is tried this many times.
CLASSIFY_ATTEMPTS = 5
CATEGORIES = ("high_intent", "warm_up", "thought_leadership", "market_intel", "ignore")
CLASSIFY_ROUTES = ("account_owner", "ae_sdr", "sdr_only", "rakesh", "intel_digest", "sourcing", "ignore")

# Who gets Rakesh's Thought leadership list and the weekly Market intel digest (47.3). The list shows at most 15 at once.
RAKESH_EMAIL = "rakesh@beacon.li"
THOUGHT_LEADERSHIP_SHOWN = 15
# An item is on the list the day it arrives and the next day, then it expires. Days are Rakesh's.
LIST_ZONE = "America/Los_Angeles"
DIGEST_EVENT = "linkedin.market_intel"
DIGEST_WEEKDAY, DIGEST_HOUR = 0, 8

# Posts with a company we don't know go to the Sourcing 3 workflow (47.4): at most 20 accounts a day, a domain once in 90 days, and 8 signals per account.
SIGNALS_SLOT = "sourcing.signals"
SIGNALS_DAILY = 20
SIGNALS_DOMAIN_DAYS = 90
SIGNALS_PER_ACCOUNT = 8
